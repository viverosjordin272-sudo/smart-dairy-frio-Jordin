"""
Lógica de negocio del módulo de lácteos.

Aquí se conectan las capas: lecturas de sensores → historia térmica del lote →
vida útil dinámica → alertas → FEFO dinámico → despacho → contrato con el CEDI.
"""
from __future__ import annotations

import json
import logging
import urllib.request
from datetime import datetime, timedelta
from functools import lru_cache

from django.conf import settings
from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from core.auditoria import registrar

from . import models as m
from .nucleo import fefo, gs1, vida_util

log = logging.getLogger("lacteos")


# =============================================================================
# Vida útil dinámica
# =============================================================================
@lru_cache(maxsize=1)
def _modelo_ml_cache(mtime: float):
    return vida_util.ModeloLineal.cargar(settings.MODELO_VIDA_UTIL)


def modelo_ml():
    if not settings.USAR_MODELO_ML:
        return None
    ruta = settings.MODELO_VIDA_UTIL
    if not ruta.exists():
        return None
    return _modelo_ml_cache(ruta.stat().st_mtime)


def _lecturas(sensor_id, inicio, fin):
    qs = (m.LecturaTemperatura.objects
          .filter(sensor_id=sensor_id, fecha_hora__gte=inicio - vida_util.HUECO_MAXIMO, fecha_hora__lt=fin)
          .order_by("fecha_hora").values_list("fecha_hora", "temperatura"))
    return list(qs)


def caracteristicas_lote(lote: m.Lote, ahora: datetime | None = None) -> tuple[dict, vida_util.ResumenTermico]:
    """Integra la historia térmica del lote hasta ``ahora`` y arma el vector de
    características usado por el modelo cinético y por el modelo ML."""
    ahora = ahora or timezone.now()
    p = lote.producto
    total = vida_util.ResumenTermico()
    acopio_sobre_6 = 0.0
    cubierto_h = 0.0
    for e in lote.etapas.all():
        ini = e.inicio
        fin = min(e.fin or ahora, ahora)
        if fin <= ini:
            continue
        if e.sensor_id:
            lect = _lecturas(e.sensor_id, ini, fin)
            r = vida_util.integrar_historia(lect, ini, fin, p.temp_ref, p.q10, p.temp_max_almacen)
        else:  # sin sensor: se asume la temperatura de referencia
            h = (fin - ini).total_seconds() / 3600
            r = vida_util.ResumenTermico(horas_equivalentes=h, horas_sin_datos=h)
        if e.etapa == m.EtapaLote.Etapa.ACOPIO:
            total.sumar(r, peso=p.peso_acopio)
            acopio_sobre_6 += r.horas_fuera_rango
        else:
            total.sumar(r)
            cubierto_h += (fin - ini).total_seconds() / 3600
    transcurrido_h = max(0.0, (ahora - lote.fecha_elaboracion).total_seconds() / 3600)
    no_cubierto = max(0.0, transcurrido_h - cubierto_h)
    total.horas_equivalentes += no_cubierto  # tiempo sin etapa: a T_ref
    total.horas_sin_datos += no_cubierto
    datos = {
        "horas_desde_elaboracion": transcurrido_h,
        "fraccion_cinetica": vida_util.fraccion_consumida(total.horas_equivalentes, p.vida_util_ref_dias),
        "horas_fuera_rango": total.horas_fuera_rango,
        "grados_hora_sobre_ref": total.grados_hora_sobre_ref,
        "temp_max": total.temp_max or p.temp_ref,
        "temp_media": total.temp_media or p.temp_ref,
        "horas_acopio_sobre_6": acopio_sobre_6,
        "producto_leche": 1.0 if p.tipo == "leche" else 0.0,
        "producto_yogur": 1.0 if p.tipo == "yogur" else 0.0,
        "producto_queso": 1.0 if p.tipo == "queso" else 0.0,
    }
    return datos, total


def recalcular_vida_lote(lote: m.Lote, ahora: datetime | None = None, generar_alertas: bool = True) -> m.Lote:
    ahora = ahora or timezone.now()
    p = lote.producto
    datos, resumen = caracteristicas_lote(lote, ahora)
    vr_cinetica = vida_util.vida_restante_dias(resumen.horas_equivalentes, p.vida_util_ref_dias)
    vr, metodo = vr_cinetica, "cinetico"
    modelo = modelo_ml()
    if modelo is not None:
        vr = min(modelo.predecir(datos), p.vida_util_ref_dias)
        metodo = "ml"
    lote.horas_equivalentes = round(resumen.horas_equivalentes, 3)
    lote.vida_restante_dias = round(vr, 2)
    lote.vencimiento_dinamico = ahora + timedelta(days=vr)
    lote.metodo_vida = metodo
    lote.resumen_termico = {
        "horas_registradas": round(resumen.horas_registradas, 2),
        "horas_sin_datos": round(resumen.horas_sin_datos, 2),
        "horas_fuera_rango": round(resumen.horas_fuera_rango, 2),
        "excursiones": resumen.excursiones,
        "temp_max": resumen.temp_max,
        "temp_media": round(resumen.temp_media, 2) if resumen.temp_media is not None else None,
        "vida_restante_cinetica": round(vr_cinetica, 2),
        "caracteristicas": {k: round(v, 4) for k, v in datos.items()},
    }
    lote.ultimo_calculo = ahora
    stock = lote.stock
    if vr <= 0 and stock > 0 and lote.estado == m.Lote.Estado.LIBERADO:
        lote.estado = m.Lote.Estado.VENCIDO
    lote.save(update_fields=["horas_equivalentes", "vida_restante_dias", "vencimiento_dinamico",
                             "metodo_vida", "resumen_termico", "ultimo_calculo", "estado"])
    if generar_alertas and stock > 0:
        if vr <= 0:
            _alerta_unica(m.Alerta.Tipo.VENCIDO, m.Alerta.Nivel.CRITICA,
                          f"Lote {lote.codigo} sin vida restante y con {stock} u en stock", lote=lote)
        elif vr < p.vida_min_despacho_dias:
            _alerta_unica(m.Alerta.Tipo.VIDA_BAJA, m.Alerta.Nivel.ADVERTENCIA,
                          f"Lote {lote.codigo}: {vr:.1f} d de vida restante (mín. {p.vida_min_despacho_dias} d)",
                          lote=lote)
    return lote


def lotes_con_stock(producto=None):
    qs = (m.Lote.objects.select_related("producto")
          .annotate(stock_actual=Sum("movimientos__cantidad"))
          .filter(stock_actual__gt=0))
    if producto:
        qs = qs.filter(producto=producto)
    return qs


def recalcular_todos(ahora=None) -> int:
    n = 0
    for lote in lotes_con_stock():
        recalcular_vida_lote(lote, ahora)
        n += 1
    return n


# =============================================================================
# Sensores y alertas
# =============================================================================
def _alerta_unica(tipo, nivel, mensaje, lote=None, sensor=None):
    """Crea la alerta solo si no hay otra abierta del mismo tipo y objeto."""
    existe = m.Alerta.objects.filter(tipo=tipo, lote=lote, sensor=sensor, atendida=False).exists()
    if existe:
        return None
    return m.Alerta.objects.create(tipo=tipo, nivel=nivel, mensaje=mensaje, lote=lote, sensor=sensor)


def registrar_lectura(codigo_sensor: str, temperatura: float, fecha_hora: datetime | None = None,
                      humedad: float | None = None, recalcular: bool = True) -> m.LecturaTemperatura:
    sensor = (m.Sensor.objects.filter(codigo=codigo_sensor).first()
              or m.Sensor.objects.filter(codigo_externo=codigo_sensor).first())
    if sensor is None:
        raise m.Sensor.DoesNotExist(codigo_sensor)
    fecha_hora = fecha_hora or timezone.now()
    if timezone.is_naive(fecha_hora):
        fecha_hora = timezone.make_aware(fecha_hora)
    if not (-30.0 <= temperatura <= 100.0):
        raise ValueError(f"Temperatura imposible: {temperatura}")
    fuera = not (sensor.temp_min <= temperatura <= sensor.temp_max)
    lectura, creada = m.LecturaTemperatura.objects.get_or_create(
        sensor=sensor, fecha_hora=fecha_hora,
        defaults={"temperatura": temperatura, "humedad": humedad, "fuera_rango": fuera})
    if not creada:
        return lectura
    if not sensor.ultima_lectura or fecha_hora >= sensor.ultima_lectura:
        sensor.ultima_lectura, sensor.ultima_temperatura = fecha_hora, temperatura
        sensor.save(update_fields=["ultima_lectura", "ultima_temperatura"])
    if fuera:
        _alerta_unica(m.Alerta.Tipo.EXCURSION, m.Alerta.Nivel.CRITICA,
                      f"{sensor.nombre}: {temperatura:.1f} °C fuera de rango "
                      f"({sensor.temp_min}–{sensor.temp_max} °C)", sensor=sensor)
    if recalcular:
        # Se recalculan los lotes que están ahora mismo en la ubicación del sensor
        # (cada 15 min o de inmediato si hay excursión).
        limite = timezone.now() - timedelta(minutes=15)
        etapas = m.EtapaLote.objects.filter(sensor=sensor, fin__isnull=True).select_related("lote__producto")
        for e in etapas:
            if fuera or not e.lote.ultimo_calculo or e.lote.ultimo_calculo < limite:
                recalcular_vida_lote(e.lote)
    return lectura


def revisar_sensores() -> int:
    """Genera alertas de sensores sin datos (llamar periódicamente)."""
    n = 0
    for s in m.Sensor.objects.filter(activo=True):
        if not s.en_linea:
            if _alerta_unica(m.Alerta.Tipo.SENSOR, m.Alerta.Nivel.ADVERTENCIA,
                             f"{s.nombre} sin lecturas desde {s.ultima_lectura or 'nunca'}", sensor=s):
                n += 1
    return n


# =============================================================================
# Recepción, producción e inventario
# =============================================================================
@transaction.atomic
def crear_lote(producto, cantidad, consumos: list[tuple[m.EntregaLeche, float]], fecha=None,
               orden=None, merma_proceso=0, sensor_camara=None, usuario=None, horas_proceso=2.0) -> m.Lote:
    """Crea el lote, sus consumos de leche, sus etapas (acopio, proceso, cámara)
    y la entrada al kárdex."""
    fecha = fecha or timezone.now()
    lote = m.Lote.objects.create(producto=producto, cantidad_producida=cantidad, fecha_elaboracion=fecha,
                                 orden=orden, unidades_merma_proceso=merma_proceso)
    for entrega, litros in consumos:
        if entrega.estado != m.EntregaLeche.Estado.ACEPTADA:
            raise ValueError(f"La entrega {entrega.codigo} no está aceptada")
        m.ConsumoLeche.objects.create(lote=lote, entrega=entrega, litros=litros)
        m.EtapaLote.objects.create(lote=lote, etapa="acopio", sensor=entrega.sensor_tanque,
                                   inicio=entrega.fecha_hora_llegada, fin=fecha)
    fin_proceso = fecha + timedelta(hours=horas_proceso)
    m.EtapaLote.objects.create(lote=lote, etapa="proceso", inicio=fecha, fin=fin_proceso)
    sensor_camara = sensor_camara or m.Sensor.objects.filter(ubicacion="camara", activo=True).first()
    m.EtapaLote.objects.create(lote=lote, etapa="camara", sensor=sensor_camara, inicio=fin_proceso)
    m.MovimientoInventario.objects.create(lote=lote, fecha=fin_proceso, tipo="entrada",
                                          cantidad=cantidad, referencia=orden.codigo if orden else "", usuario=usuario)
    if orden and orden.estado == m.OrdenProduccion.Estado.PLAN:
        orden.estado = m.OrdenProduccion.Estado.PROCESO
        orden.save(update_fields=["estado"])
    return lote


def registrar_merma(lote: m.Lote, cantidad: int, motivo: str, usuario=None):
    m.MovimientoInventario.objects.create(lote=lote, tipo="merma", cantidad=cantidad, referencia=motivo[:60],
                                          usuario=usuario)
    _cerrar_si_agotado(lote)


def _cerrar_si_agotado(lote: m.Lote, cuando=None):
    if lote.stock <= 0:
        m.EtapaLote.objects.filter(lote=lote, etapa="camara", fin__isnull=True).update(fin=cuando or timezone.now())
        if lote.estado == m.Lote.Estado.LIBERADO:
            lote.estado = m.Lote.Estado.AGOTADO
            lote.save(update_fields=["estado"])


# =============================================================================
# FEFO dinámico
# =============================================================================
def disponibles_para(producto) -> list[fefo.LoteDisponible]:
    res = []
    for l in lotes_con_stock(producto):
        res.append(fefo.LoteDisponible(
            codigo=l.codigo, producto=producto.codigo, fecha_elaboracion=l.fecha_elaboracion,
            vencimiento_nominal=l.vencimiento_nominal, stock=l.stock_actual,
            vida_restante_dias=l.vida_restante_dias if l.vida_restante_dias is not None else producto.vida_util_ref_dias,
            estado=l.estado))
    return res


def ranking(producto, politica=fefo.FEFO_DINAMICO):
    return fefo.ordenar([d for d in disponibles_para(producto) if d.estado == "liberado"], politica)


@transaction.atomic
def ejecutar_despacho(cliente, lineas: list[dict], usuario=None, pedido=None, vehiculo=None,
                      politica="fefo_dinamico", origen="operador", propuesta=None, fecha=None,
                      tiempo_planificacion_min=None, km=None) -> m.Despacho:
    """Crea el despacho con lotes concretos. Valida stock, estado y vida mínima.
    ``lineas`` = [{"lote": código, "cantidad": n}]"""
    fecha = fecha or timezone.now()
    d = m.Despacho.objects.create(cliente=cliente, pedido=pedido, vehiculo=vehiculo, politica=politica,
                                  origen_decision=origen, propuesta=propuesta, fecha_programada=fecha,
                                  aprobado_por=usuario, tiempo_planificacion_min=tiempo_planificacion_min, km=km)
    for ln in lineas:
        lote = m.Lote.objects.select_for_update().get(codigo=ln["lote"])
        cant = int(ln["cantidad"])
        if cant <= 0:
            continue
        if lote.stock < cant:
            raise ValueError(f"Stock insuficiente en {lote.codigo}: {lote.stock} < {cant}")
        if lote.estado != m.Lote.Estado.LIBERADO:
            raise ValueError(f"El lote {lote.codigo} está {lote.get_estado_display()}")
        m.DespachoLinea.objects.create(despacho=d, lote=lote, cantidad=cant, vida_restante_dias=lote.vida_restante_dias)
        m.MovimientoInventario.objects.create(lote=lote, fecha=fecha, tipo="salida", cantidad=cant,
                                              referencia=d.codigo, usuario=usuario)
        _cerrar_si_agotado(lote, fecha)
    d.sscc = gs1.sscc(settings.GS1_PREFIJO_EMPRESA, d.pk)
    d.save(update_fields=["sscc"])
    if pedido:
        pedido.estado = m.Pedido.Estado.DESPACHADO
        pedido.save(update_fields=["estado"])
    registrar(usuario.username if usuario else "sistema", "usuario" if usuario else "sistema",
              "crear_despacho", d.codigo, {"lineas": lineas, "origen": origen, "politica": politica})
    if cliente.tipo == m.Cliente.Tipo.CEDI:
        enviar_contrato_cedi(d)
    return d


# =============================================================================
# Transporte
# =============================================================================
def iniciar_transito(despacho: m.Despacho, cuando=None):
    cuando = cuando or timezone.now()
    despacho.estado, despacho.fecha_salida = m.Despacho.Estado.EN_RUTA, cuando
    despacho.save(update_fields=["estado", "fecha_salida"])
    sensor = despacho.vehiculo.sensor if despacho.vehiculo else None
    for ln in despacho.lineas.all():
        m.EtapaLote.objects.create(lote=ln.lote, etapa="transito", sensor=sensor, inicio=cuando)


def cerrar_entrega(despacho: m.Despacho, cuando=None):
    cuando = cuando or timezone.now()
    despacho.estado, despacho.fecha_entrega = m.Despacho.Estado.ENTREGADO, cuando
    req = despacho.pedido.fecha_requerida if despacho.pedido else None
    despacho.a_tiempo = (cuando <= req) if req else True
    if despacho.vehiculo and despacho.vehiculo.sensor and despacho.fecha_salida:
        t = m.LecturaTemperatura.objects.filter(sensor=despacho.vehiculo.sensor,
                                                fecha_hora__range=(despacho.fecha_salida, cuando))
        despacho.temp_max_transito = t.aggregate(x=Max("temperatura"))["x"]
    despacho.save()
    lotes = [ln.lote_id for ln in despacho.lineas.all()]
    m.EtapaLote.objects.filter(lote_id__in=lotes, etapa="transito", fin__isnull=True).update(fin=cuando)
    if despacho.pedido:
        despacho.pedido.estado = m.Pedido.Estado.ENTREGADO
        despacho.pedido.save(update_fields=["estado"])



# =============================================================================
# Trazabilidad
# =============================================================================
def trazabilidad(lote: m.Lote) -> dict:
    """Genealogía completa: animal → ordeño → entrega → lote → despacho → cliente."""
    consumos = lote.consumos.select_related("entrega__proveedor").all()
    entregas = []
    animales = {}
    for c in consumos:
        e = c.entrega
        ordenos = list(e.ordenos.select_related("animal__potrero").all())
        for o in ordenos:
            a = o.animal
            animales[a.codigo] = {
                "codigo": a.codigo, "nombre": a.nombre, "raza": a.raza,
                "potrero": a.potrero.nombre if a.potrero else None,
                "lat": a.potrero.latitud if a.potrero else None,
                "lon": a.potrero.longitud if a.potrero else None,
            }
        entregas.append({
            "codigo": e.codigo, "proveedor": e.proveedor.nombre, "tipo_proveedor": e.proveedor.get_tipo_display(),
            "fecha": e.fecha_hora_llegada.isoformat(), "litros_entrega": e.litros, "litros_usados": c.litros,
            "temperatura_llegada": e.temperatura_llegada, "estado": e.estado,
            "ordenos": [{"animal": o.animal.codigo, "fecha": o.fecha_hora.isoformat(), "turno": o.turno,
                         "litros": o.litros} for o in ordenos],
            "analisis": [{"fecha": a.fecha.isoformat(), "aprobado": a.aprobado, "grasa": a.grasa_pct,
                          "acidez": a.acidez_dornic, "antibioticos": a.antibioticos} for a in e.analisis.all()],
        })
    despachos = [{
        "despacho": ln.despacho.codigo, "cliente": ln.despacho.cliente.nombre,
        "tipo_cliente": ln.despacho.cliente.get_tipo_display(), "cantidad": ln.cantidad,
        "fecha": ln.despacho.fecha_programada.isoformat(), "estado": ln.despacho.estado,
        "vida_restante_al_despachar": ln.vida_restante_dias,
    } for ln in lote.despachos.select_related("despacho__cliente")]
    origen_completo = bool(entregas) and all(e["ordenos"] for e in entregas
                                              if e["tipo_proveedor"].startswith("Hato"))
    return {
        "lote": lote.codigo, "producto": lote.producto.nombre, "gtin": lote.producto.gtin,
        "cadena_gs1": lote.cadena_gs1, "url_procedencia": lote.url_procedencia,
        "fecha_elaboracion": lote.fecha_elaboracion.isoformat(),
        "vencimiento_nominal": lote.vencimiento_nominal.isoformat() if lote.vencimiento_nominal else None,
        "vida_restante_dias": lote.vida_restante_dias, "metodo_vida": lote.metodo_vida,
        "estado": lote.estado, "stock": lote.stock, "resumen_termico": lote.resumen_termico,
        "etapas": [{"etapa": e.etapa, "sensor": e.sensor.codigo if e.sensor else None,
                    "inicio": e.inicio.isoformat(), "fin": e.fin.isoformat() if e.fin else None}
                   for e in lote.etapas.select_related("sensor")],
        "entregas": entregas, "animales": list(animales.values()), "despachos": despachos,
        "analisis_lote": [{"fecha": a.fecha.isoformat(), "aprobado": a.aprobado, "ph": a.ph}
                          for a in lote.analisis.all()],
        "origen_completo": origen_completo,
    }


# =============================================================================
# Contrato de datos «despacho de planta → recepción en CEDI»
# =============================================================================
def contrato_despacho(d: m.Despacho) -> dict:
    lineas = []
    for ln in d.lineas.select_related("lote__producto"):
        l, p = ln.lote, ln.lote.producto
        lineas.append({
            "gtin": gs1.gtin14(p.gtin), "producto": p.nombre, "lote": l.codigo, "cantidad": ln.cantidad,
            "unidad": p.unidad, "fecha_elaboracion": timezone.localtime(l.fecha_elaboracion).date().isoformat(),
            "fecha_vencimiento": l.vencimiento_nominal.isoformat() if l.vencimiento_nominal else None,
            "vida_restante_dias": ln.vida_restante_dias,
            "fecha_vencimiento_dinamica": l.vencimiento_dinamico.isoformat() if l.vencimiento_dinamico else None,
            "temperatura_almacenamiento_c": {"min": 0.0, "max": p.temp_max_almacen},
            "url_procedencia": l.url_procedencia,
        })
    return {
        "version": "1.0",
        "tipo": "despacho_planta_cedi",
        "planta": settings.PLANTA["codigo"],
        "id_despacho": d.codigo,
        "sscc": d.sscc,
        "fecha_despacho": d.fecha_programada.isoformat(),
        "transporte": {
            "vehiculo": d.vehiculo.placa if d.vehiculo else None,
            "refrigerado": d.vehiculo.refrigerado if d.vehiculo else None,
            "temperatura_max_transito_c": d.temp_max_transito,
        },
        "lineas": lineas,
    }


def enviar_contrato_cedi(d: m.Despacho) -> dict:
    payload = contrato_despacho(d)
    if not settings.CEDI_API_URL:
        d.respuesta_cedi = {"estado": "no_enviado", "motivo": "CEDI_API_URL no configurada"}
        d.save(update_fields=["respuesta_cedi"])
        return d.respuesta_cedi
    req = urllib.request.Request(settings.CEDI_API_URL, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Token {settings.CEDI_API_TOKEN}"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            d.respuesta_cedi = {"estado": "enviado", "http": r.status, "cuerpo": r.read().decode()[:500]}
            d.contrato_enviado = True
    except Exception as exc:  # API del CEDI caída: queda registrado para reintento
        d.respuesta_cedi = {"estado": "error", "detalle": str(exc)}
        log.warning("No se pudo enviar el contrato al CEDI: %s", exc)
    d.save(update_fields=["respuesta_cedi", "contrato_enviado"])
    registrar("sistema", "sistema", "enviar_contrato_cedi", d.codigo, d.respuesta_cedi,
              "ok" if d.contrato_enviado else "error")
    return d.respuesta_cedi


# =============================================================================
# Indicadores (KPI) por eslabón
# =============================================================================
def kpis(dias: int = 30) -> dict:
    ahora = timezone.now()
    desde = ahora - timedelta(days=dias)
    ent = m.EntregaLeche.objects.filter(fecha_hora_llegada__gte=desde)
    n_ent = ent.count()
    rech = ent.filter(estado="rechazada").count()
    t_rec = [e.tiempo_recepcion_min for e in ent if e.tiempo_recepcion_min is not None]
    lotes = m.Lote.objects.filter(fecha_elaboracion__gte=desde)
    producidas = lotes.aggregate(s=Sum("cantidad_producida"))["s"] or 0
    merma = -(m.MovimientoInventario.objects.filter(fecha__gte=desde, tipo="merma")
              .aggregate(s=Sum("cantidad"))["s"] or 0)
    devol = m.MovimientoInventario.objects.filter(fecha__gte=desde, tipo="devolucion").aggregate(s=Sum("cantidad"))["s"] or 0
    litros_usados = m.ConsumoLeche.objects.filter(lote__in=lotes).aggregate(s=Sum("litros"))["s"] or 0
    conteos = m.ConteoFisico.objects.filter(fecha__gte=desde)
    exactitud = (sum(c.exactitud_pct for c in conteos) / conteos.count()) if conteos.exists() else None
    desp = m.Despacho.objects.filter(fecha_programada__gte=desde)
    entregados = desp.filter(estado="entregado")
    con_reclamo = set(m.Reclamo.objects.filter(fecha__gte=desde).values_list("lote__despachos__despacho_id", flat=True))
    perfectos = sum(1 for d in entregados if d.a_tiempo and d.pk not in con_reclamo)
    agg_desp = desp.aggregate(km=Sum("km"), costo=Sum("costo"), co2=Sum("co2_kg"))
    stock_lotes = lotes_con_stock()
    riesgo = [l for l in stock_lotes if l.vida_restante_dias is not None
              and l.vida_restante_dias < l.producto.vida_min_despacho_dias]
    retiros = [r.minutos for r in m.RetiroLote.objects.filter(cierre__isnull=False)]
    pedidos = m.Pedido.objects.filter(fecha__gte=desde, despachos__fecha_entrega__isnull=False).distinct()
    ciclos = []
    for p in pedidos:
        d = p.despachos.filter(fecha_entrega__isnull=False).order_by("fecha_entrega").first()
        if d:
            ciclos.append((d.fecha_entrega - p.fecha).total_seconds() / 3600)
    ordenes = m.OrdenProduccion.objects.filter(fecha_plan__gte=desde.date())
    plan = ordenes.aggregate(s=Sum("cantidad_plan"))["s"] or 0
    return {
        "periodo_dias": dias,
        "abastecimiento": {
            "litros_recibidos": round(ent.aggregate(s=Sum("litros"))["s"] or 0, 1),
            "entregas": n_ent,
            "litros_por_proveedor": list(ent.values("proveedor__nombre").annotate(litros=Sum("litros")).order_by("-litros")),
        },
        "recepcion": {
            "rechazo_pct": round(100 * rech / n_ent, 2) if n_ent else None,
            "tiempo_recepcion_min": round(sum(t_rec) / len(t_rec), 1) if t_rec else None,
        },
        "produccion": {
            "unidades_producidas": producidas,
            "cumplimiento_plan_pct": round(100 * producidas / plan, 1) if plan else None,
            "litros_por_unidad": round(litros_usados / producidas, 3) if producidas else None,
            "merma_proceso": lotes.aggregate(s=Sum("unidades_merma_proceso"))["s"] or 0,
        },
        "almacenamiento": {
            "lotes_con_stock": stock_lotes.count(),
            "unidades_en_stock": sum(l.stock_actual for l in stock_lotes),
            "lotes_en_riesgo": len(riesgo),
            "unidades_vencidas": merma,
            "merma_pct": round(100 * merma / producidas, 2) if producidas else None,
            "exactitud_inventario_pct": round(exactitud, 2) if exactitud is not None else None,
            "excursiones": m.Alerta.objects.filter(tipo="excursion", fecha__gte=desde).count(),
        },
        "distribucion": {
            "despachos": desp.count(),
            "pedido_perfecto_pct": round(100 * perfectos / entregados.count(), 1) if entregados.exists() else None,
            "ciclo_pedido_h": round(sum(ciclos) / len(ciclos), 1) if ciclos else None,
        },
        "transporte": {
            "entregas_a_tiempo_pct": round(100 * entregados.filter(a_tiempo=True).count() / entregados.count(), 1)
            if entregados.exists() else None,
            "km": round(agg_desp["km"] or 0, 1),
            "costo_total": float(agg_desp["costo"] or 0),
            "costo_por_entrega": round(float(agg_desp["costo"] or 0) / entregados.count(), 2) if entregados.exists() else None,
            "co2_kg": round(agg_desp["co2"] or 0, 1),
        },
        "cliente": {
            "reclamos": m.Reclamo.objects.filter(fecha__gte=desde, tipo="reclamo").count(),
            "devoluciones_unidades": devol,
            "tiempo_retiro_min": round(sum(retiros) / len(retiros), 1) if retiros else None,
        },
    }
