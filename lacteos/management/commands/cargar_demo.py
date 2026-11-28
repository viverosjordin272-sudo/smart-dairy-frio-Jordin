"""
Carga datos de DEMOSTRACIÓN (sintéticos) para probar todas las pantallas.

    python manage.py cargar_demo --limpiar

Simula 6 semanas de operación: las 3 primeras con la práctica actual
(despacho FIFO por el operador) y las 3 últimas con el agente y FEFO dinámico.

IMPORTANTE: estos datos NO son resultados. Para el informe, los experimentos
E1–E3, el SUS y la línea base deben salir de datos reales recogidos en planta.
Este comando no crea simulacros E1 ni encuestas SUS.
"""
import math
import random
from datetime import timedelta

from django.contrib.auth.models import Permission, User
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from core.models import RegistroAuditoria, TokenAPI
from lacteos import agente, servicios
from lacteos import models as m
from lacteos.nucleo import fefo, gs1

DIAS = 42
DIA_CAMBIO = 21  # desde este día se usa la solución (agente + FEFO dinámico)


def km_entre(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, [a[0], a[1], b[0], b[1]])
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


class Command(BaseCommand):
    help = "Carga 6 semanas de datos sintéticos de demostración"

    def add_arguments(self, parser):
        parser.add_argument("--limpiar", action="store_true", help="Borra los datos del módulo antes de cargar")
        parser.add_argument("--semilla", type=int, default=2026)

    def handle(self, *args, **o):
        self.rng = random.Random(o["semilla"])
        if o["limpiar"]:
            self._limpiar()
        with transaction.atomic():
            self._maestros()
        self.inicio = timezone.localtime(timezone.now()).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=DIAS)
        self.stdout.write("Generando lecturas de sensores…")
        self._lecturas()
        self.stdout.write("Simulando la operación diaria (puede tardar 1–3 minutos)…")
        for d in range(DIAS):  # hasta ayer
            with transaction.atomic():
                self._dia(d)
            if d % 7 == 0:
                self.stdout.write(f"  día {d}/{DIAS}")
        self.stdout.write("Ensayos de vida útil y recálculo final…")
        self._ensayos()
        servicios.recalcular_todos()
        try:
            call_command("entrenar_vida_util")
            servicios.recalcular_todos()
        except Exception as exc:  # scikit-learn no instalado: se queda el modelo cinético
            self.stdout.write(self.style.WARNING(f"No se entrenó el modelo ML: {exc}"))
        self._resumen()

    # ------------------------------------------------------------------ limpieza
    def _limpiar(self):
        for modelo in [m.PuntoGPS, m.DespachoLinea, m.Despacho, m.PropuestaAgente, m.PedidoLinea, m.Pedido,
                       m.Reclamo, m.RetiroLote, m.SimulacroRastreo, m.EvaluacionSUS, m.ConteoFisico,
                       m.MovimientoInventario, m.Alerta, m.EnsayoVidaUtil, m.AnalisisCalidad, m.EtapaLote,
                       m.ConsumoLeche, m.Lote, m.OrdenProduccion, m.LecturaTemperatura, m.EntregaLeche, m.Ordeno,
                       m.Animal, m.Potrero, m.Vehiculo, m.Cliente, m.Producto, m.Sensor, m.Proveedor]:
            modelo.objects.all().delete()
        RegistroAuditoria.objects.all().delete()
        self.stdout.write("Datos anteriores eliminados.")

    # ------------------------------------------------------------------ maestros
    def _maestros(self):
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@upec.edu.ec", "admin123")
        resp, _ = User.objects.get_or_create(username="responsable", defaults={"is_staff": True,
                                                                             "first_name": "Responsable de planta"})
        resp.set_password("responsable123")
        resp.save()
        resp.user_permissions.add(*Permission.objects.filter(content_type__app_label="lacteos"))
        resp.user_permissions.add(Permission.objects.get(codename="view_registroauditoria"))
        oper, _ = User.objects.get_or_create(username="operador", defaults={"is_staff": True, "first_name": "Operador"})
        oper.set_password("operador123")
        oper.save()
        oper.user_permissions.add(*Permission.objects.filter(content_type__app_label="lacteos")
                                  .exclude(codename="change_propuestaagente"))
        self.responsable = resp

        self.tokens = {}
        for nombre, alc in [("node-red-sensores", "sensores"), ("n8n-odoo", "integracion,lectura"),
                            ("agente-mcp", "agente"), ("power-bi", "analitica,lectura"), ("cedi", "lectura")]:
            t, _ = TokenAPI.objects.get_or_create(nombre=nombre, defaults={"alcances": alc})
            self.tokens[nombre] = t.clave

        P = m.Proveedor
        # Coordenadas APROXIMADAS de Tulcán: reemplazar por las levantadas en QGIS.
        self.hato = P.objects.create(codigo="HATO-UPEC", nombre="Hato del centro experimental UPEC",
                                     tipo=P.Tipo.HATO_UPEC, latitud=0.8235, longitud=-77.7090)
        self.prods = [
            P.objects.create(codigo="PROD-01", nombre="Productor 1 (pequeño productor)", tipo=P.Tipo.PRODUCTOR,
                             latitud=0.7960, longitud=-77.7450),
            P.objects.create(codigo="PROD-02", nombre="Productor 2 (pequeño productor)", tipo=P.Tipo.PRODUCTOR,
                             latitud=0.8400, longitud=-77.6900),
        ]
        P.objects.create(codigo="INS-01", nombre="Proveedor de cultivos y envases", tipo=P.Tipo.INSUMOS,
                         latitud=0.8110, longitud=-77.7200)
        potreros = [m.Potrero.objects.create(codigo=f"POT-{i}", nombre=f"Potrero {i}", proveedor=self.hato,
                                             latitud=0.8235 + 0.002 * i, longitud=-77.7090 - 0.002 * i, area_ha=2.5 + i)
                    for i in range(1, 4)]
        nombres = ["Lucera", "Paloma", "Estrella", "Canela", "Morena", "Perla", "Luna", "Nube", "Rosita", "Manchas",
                   "Princesa", "Linda"]
        razas = ["Holstein", "Holstein", "Jersey", "Brown Swiss"]
        self.animales = [m.Animal.objects.create(codigo=f"EC-UPEC-{i + 1:03d}", nombre=n, raza=razas[i % 4],
                                                 proveedor=self.hato, potrero=potreros[i % 3])
                         for i, n in enumerate(nombres)]

        S = m.Sensor
        self.tanque = S.objects.create(codigo="TQ-01", nombre="Tanque de enfriamiento", ubicacion="tanque",
                                       temp_min=0, temp_max=6, intervalo_min=5)
        self.camara = S.objects.create(codigo="CAM-01", codigo_externo="smart-dairy-frio",
                                       nombre="Cámara de producto terminado", ubicacion="camara",
                                       temp_min=0, temp_max=6, intervalo_min=5)
        self.sveh = S.objects.create(codigo="VEH-01", nombre="Furgón refrigerado", ubicacion="vehiculo",
                                     temp_min=0, temp_max=8, intervalo_min=5)
        self.vehiculo = m.Vehiculo.objects.create(placa="CAA-0001", descripcion="Furgón refrigerado 1,5 t",
                                                  sensor=self.sveh, costo_km=0.45, factor_co2_kg_km=0.27)

        Pr = m.Producto
        self.leche = Pr.objects.create(codigo="LP1L", nombre="Leche pasteurizada 1 L", tipo="leche",
                                       gtin=gs1.completar_gtin("786000000001"), contenido="1 L",
                                       litros_leche_por_unidad=1.0, vida_util_ref_dias=10, q10=2.5,
                                       vida_min_despacho_dias=3, precio=1.00)
        self.yogur = Pr.objects.create(codigo="YG1L", nombre="Yogur natural 1 L", tipo="yogur",
                                       gtin=gs1.completar_gtin("786000000002"), contenido="1 L",
                                       litros_leche_por_unidad=1.05, vida_util_ref_dias=21, q10=2.2,
                                       vida_min_despacho_dias=6, precio=2.20)
        self.queso = Pr.objects.create(codigo="QF500", nombre="Queso fresco 500 g", tipo="queso",
                                       gtin=gs1.completar_gtin("786000000003"), contenido="500 g",
                                       litros_leche_por_unidad=3.4, vida_util_ref_dias=15, q10=2.4,
                                       vida_min_despacho_dias=4, precio=3.50)

        C = m.Cliente
        self.clientes = [
            C.objects.create(codigo="CLI-TIENDA", nombre="Tienda UPEC", tipo="tienda", latitud=0.8125,
                             longitud=-77.7168, vida_min_requerida_dias=3),
            C.objects.create(codigo="CLI-COMEDOR", nombre="Comedor universitario", tipo="comedor", latitud=0.8130,
                             longitud=-77.7185, vida_min_requerida_dias=2),
            C.objects.create(codigo="CLI-ONLINE", nombre="Clientes de la tienda en línea", tipo="online",
                             latitud=0.8090, longitud=-77.7230, vida_min_requerida_dias=4),
            C.objects.create(codigo="CEDI-UPEC", nombre="Centro de distribución UPEC", tipo="cedi", latitud=0.8070,
                             longitud=-77.7120, vida_min_requerida_dias=5),
            C.objects.create(codigo="CLI-MINI", nombre="Minimarket del centro de Tulcán", tipo="tienda",
                             latitud=0.8140, longitud=-77.7300, vida_min_requerida_dias=3),
        ]
        # unidades diarias promedio por cliente: (leche, yogur, queso)
        # (algo menor que la producción para que el stock envejezca y se vea el efecto de la política)
        self.demanda = {"CLI-TIENDA": (50, 12, 4), "CLI-COMEDOR": (60, 9, 5), "CLI-ONLINE": (18, 7, 3),
                        "CEDI-UPEC": (50, 15, 4), "CLI-MINI": (32, 9, 3)}

    # ------------------------------------------------------------------ sensores
    def _serie(self, sensor, base, ruido, eventos):
        objs, t = [], self.inicio
        fin = timezone.now()
        paso = timedelta(minutes=15)
        while t <= fin:
            v = base + self.rng.gauss(0, ruido) + 0.4 * math.sin(2 * math.pi * (t.hour + t.minute / 60) / 24)
            for (ini, dur_h, pico) in eventos:
                if ini <= t < ini + timedelta(hours=dur_h):
                    v = pico + self.rng.gauss(0, 0.6)
            objs.append(m.LecturaTemperatura(sensor=sensor, fecha_hora=t, temperatura=round(v, 2),
                                             humedad=round(80 + self.rng.gauss(0, 3), 1),
                                             fuera_rango=not (sensor.temp_min <= v <= sensor.temp_max)))
            t += paso
        m.LecturaTemperatura.objects.bulk_create(objs, batch_size=2000)
        ultima = objs[-1]
        sensor.ultima_lectura, sensor.ultima_temperatura = ultima.fecha_hora, ultima.temperatura
        sensor.intervalo_min = 15
        sensor.save()
        for (ini, dur_h, pico) in eventos:
            m.Alerta.objects.create(tipo="excursion", nivel="danger", sensor=sensor, fecha=ini, atendida=ini < fin - timedelta(days=2),
                                    mensaje=f"{sensor.nombre}: ~{pico:.1f} °C durante {dur_h:.1f} h (fuera de rango)")

    def _evento(self, dur=(2, 5), pico=(8.5, 12)):
        dia = self.rng.randint(1, DIAS - 1)
        hora = self.rng.randint(0, 22)
        return (self.inicio + timedelta(days=dia, hours=hora), self.rng.uniform(*dur), self.rng.uniform(*pico))

    def _lecturas(self):
        self._serie(self.camara, 3.6, 0.35, [self._evento() for _ in range(7)])
        self._serie(self.tanque, 3.9, 0.4, [self._evento((1, 3), (7, 9)) for _ in range(4)])

    # ------------------------------------------------------------------ operación diaria
    def _en(self, d, h, mi=0):
        return self.inicio + timedelta(days=d, hours=h, minutes=mi)

    def _dia(self, d):
        ahora = timezone.now()
        if self._en(d, 6) > ahora:
            return
        base = d < DIA_CAMBIO
        # Ordeños AM y PM del día anterior/actual
        ordenos = []
        for a in self.animales:
            for turno, h in (("pm", -9), ("am", 6)):
                ordenos.append(m.Ordeno.objects.create(animal=a, fecha_hora=self._en(d, h), turno=turno,
                                                       litros=round(self.rng.uniform(6, 11), 1)))
        entregas = []
        e = m.EntregaLeche.objects.create(proveedor=self.hato, fecha_hora_llegada=self._en(d, 7),
                                          litros=round(sum(o.litros for o in ordenos), 1),
                                          temperatura_llegada=round(self.rng.uniform(3.5, 5.5), 1),
                                          sensor_tanque=self.tanque)
        e.ordenos.set(ordenos)
        entregas.append(e)
        for i, pr in enumerate(self.prods):
            entregas.append(m.EntregaLeche.objects.create(
                proveedor=pr, fecha_hora_llegada=self._en(d, 7, 40 + 25 * i), litros=round(self.rng.uniform(150, 230)),
                temperatura_llegada=round(self.rng.uniform(5.5, 12.0), 1), sensor_tanque=self.tanque))
        for e in entregas:
            rechazo = e.proveedor.tipo == "productor" and self.rng.random() < 0.07
            antib = rechazo and self.rng.random() < 0.5
            m.AnalisisCalidad.objects.create(
                entrega=e, fecha=e.fecha_hora_llegada + timedelta(minutes=8),
                grasa_pct=round(self.rng.uniform(3.2, 4.1), 2), proteina_pct=round(self.rng.uniform(3.0, 3.4), 2),
                solidos_totales_pct=round(self.rng.uniform(11.5, 12.8), 2), densidad=round(self.rng.uniform(1.029, 1.032), 4),
                acidez_dornic=round(self.rng.uniform(19, 21) if rechazo and not antib else self.rng.uniform(14, 17), 1),
                prueba_alcohol_ok=not (rechazo and not antib), antibioticos=antib, aprobado=not rechazo, responsable="Laboratorio")
            e.estado = "rechazada" if rechazo else "aceptada"
            e.motivo_rechazo = ("Antibióticos positivos" if antib else "Acidez alta") if rechazo else ""
            e.fecha_hora_fin_recepcion = e.fecha_hora_llegada + timedelta(
                minutes=self.rng.uniform(25, 45) if base else self.rng.uniform(8, 15))
            e.save()
        aceptadas = [e for e in entregas if e.estado == "aceptada"]

        # Producción
        plan = [(self.leche, 235 + self.rng.randint(-10, 10))]
        plan.append((self.yogur, 120) if d % 2 == 0 else (self.queso, 45))
        for i, (prod, cant) in enumerate(plan):
            litros = cant * prod.litros_leche_por_unidad * self.rng.uniform(0.98, 1.04)
            consumos, resta = [], litros
            for e in aceptadas:
                toma = min(resta, e.litros_disponibles)
                if toma > 0:
                    consumos.append((e, round(toma, 1)))
                    resta -= toma
            if resta > 1:
                cant = int(cant * (litros - resta) / litros)
            if cant <= 0:
                continue
            orden = m.OrdenProduccion.objects.create(producto=prod, fecha_plan=self._en(d, 0).date(),
                                                     cantidad_plan=plan[i][1], estado="terminada")
            servicios.crear_lote(prod, cant, consumos, self._en(d, 9, 30 * i), orden,
                                 merma_proceso=self.rng.randint(0, 4), sensor_camara=self.camara)

        # Pedidos del día
        self._recalcular(self._en(d, 10))
        pedidos = []
        for c in self.clientes:
            p = m.Pedido.objects.create(cliente=c, fecha=self._en(d, 8, self.rng.randint(0, 50)),
                                        fecha_requerida=self._en(d, 14),
                                        canal="ecommerce" if c.tipo == "online" else ("cedi" if c.tipo == "cedi" else "directo"))
            for prod, media in zip((self.leche, self.yogur, self.queso), self.demanda[c.codigo]):
                q = max(0, int(self.rng.gauss(media, media * 0.15)))
                if q:
                    m.PedidoLinea.objects.create(pedido=p, producto=prod, cantidad=q)
            pedidos.append(p)

        # Despachos: práctica actual (FIFO, operador) frente a solución (agente + FEFO dinámico)
        planta = (0.8118, -77.7176)  # planta (aproximada)
        for i, p in enumerate(pedidos):
            t = self._en(d, 10, 30 + 50 * i)
            km = round(2 * 1.35 * km_entre(planta, (p.cliente.latitud, p.cliente.longitud)) + self.rng.uniform(0.2, 1), 1)
            try:
                if base:
                    lineas = []
                    for pl in p.lineas.select_related("producto"):
                        r = fefo.asignar(servicios.disponibles_para(pl.producto), pl.cantidad, fefo.FIFO)
                        lineas += [{"lote": a.lote, "cantidad": a.cantidad} for a in r.asignaciones]
                    if not lineas:
                        continue
                    desp = servicios.ejecutar_despacho(p.cliente, lineas, None, p, self.vehiculo, "fifo", "operador",
                                                       fecha=t, tiempo_planificacion_min=round(self.rng.uniform(8, 22), 1), km=km)
                else:
                    prop = agente.generar_propuesta(p, usar_llm=False, fecha=t - timedelta(minutes=2))
                    if self.rng.random() < 0.06:
                        agente.rechazar(prop, self.responsable, "Prefiere otro lote por disposición en cámara")
                        prop = agente.generar_propuesta(p, usar_llm=False, fecha=t - timedelta(minutes=1))
                    if not prop.lineas:
                        continue
                    desp = agente.aprobar(prop, self.responsable, self.vehiculo, correcta=True, km=km, fecha=t)
            except ValueError:
                continue
            self._transito(desp, t, planta)
            # Devoluciones: el cliente rechaza producto con menos vida de la que exige
            for ln in desp.lineas.select_related("lote__producto"):
                vida_real = ln.lote.vida_restante_dias or 0
                if vida_real < p.cliente.vida_min_requerida_dias:
                    cant = max(1, int(ln.cantidad * self.rng.uniform(0.3, 0.8)))
                    r = m.Reclamo.objects.create(cliente=p.cliente, lote=ln.lote, fecha=t + timedelta(hours=5),
                                                 tipo="devolucion", cantidad=cant, abierto=False,
                                                 motivo=f"Producto con {vida_real:.1f} d de vida (exige {p.cliente.vida_min_requerida_dias} d)",
                                                 resolucion="Reposición")
                    m.MovimientoInventario.objects.create(lote=ln.lote, fecha=r.fecha, tipo="devolucion", cantidad=cant, referencia=r.codigo)
                    m.MovimientoInventario.objects.create(lote=ln.lote, fecha=r.fecha, tipo="merma", cantidad=cant, referencia=f"Devolución {r.codigo}")

        # Cierre del día: lo vencido en cámara se da de baja (merma)
        cierre = self._en(d, 18)
        self._recalcular(cierre)
        for l in servicios.lotes_con_stock():
            if (l.vida_restante_dias or 0) <= 0:
                m.MovimientoInventario.objects.create(lote=l, fecha=cierre, tipo="merma", cantidad=l.stock_actual,
                                                      referencia="Vencido en cámara")
                servicios._cerrar_si_agotado(l, cierre)
        # Conteo físico semanal
        if d % 7 == 6:
            for l in list(servicios.lotes_con_stock())[:5]:
                sis = l.stock_actual
                dif = self.rng.randint(-6, 3) if base else self.rng.choice([0, 0, 0, -1, 1])
                fis = max(0, sis + dif)
                m.ConteoFisico.objects.create(lote=l, fecha=cierre, cantidad_sistema=sis, cantidad_fisica=fis)
                if dif:
                    m.MovimientoInventario.objects.create(lote=l, fecha=cierre, tipo="ajuste", cantidad=fis - sis,
                                                          referencia="Conteo físico")

    def _recalcular(self, cuando):
        for l in servicios.lotes_con_stock():
            servicios.recalcular_vida_lote(l, cuando, generar_alertas=False)

    def _transito(self, d, t, planta):
        salida = t + timedelta(minutes=5)
        llegada = salida + timedelta(minutes=25 + 2 * (d.km or 5))
        if llegada > timezone.now():
            return
        servicios.iniciar_transito(d, salida)
        destino = (d.cliente.latitud, d.cliente.longitud)
        n = 10
        lecturas = []
        for k in range(n + 1):
            f = k / n
            ts = salida + (llegada - salida) * f
            m.PuntoGPS.objects.create(despacho=d, fecha_hora=ts,
                                      latitud=planta[0] + (destino[0] - planta[0]) * f + self.rng.gauss(0, 0.0004),
                                      longitud=planta[1] + (destino[1] - planta[1]) * f + self.rng.gauss(0, 0.0004),
                                      velocidad_kmh=round(self.rng.uniform(15, 45), 1))
            v = 4.5 + self.rng.gauss(0, 0.6) + (3.5 if self.rng.random() < 0.05 else 0)
            lecturas.append(m.LecturaTemperatura(sensor=self.sveh, fecha_hora=ts.replace(second=k, microsecond=0),
                                                 temperatura=round(v, 2), fuera_rango=v > self.sveh.temp_max))
        m.LecturaTemperatura.objects.bulk_create(lecturas, ignore_conflicts=True)
        servicios.cerrar_entrega(d, llegada)

    # ------------------------------------------------------------------ ensayos de vida útil (F8)
    def _ensayos(self):
        """Etiquetas sintéticas: la vida real se simula con un Q10 distinto al supuesto
        y ruido, para que el modelo ML tenga algo que corregir."""
        lotes = list(m.Lote.objects.select_related("producto").order_by("?")[:60])
        for l in lotes:
            t0 = l.fecha_elaboracion + timedelta(days=self.rng.uniform(1, 4))
            if t0 > timezone.now():
                continue
            datos, resumen = servicios.caracteristicas_lote(l, t0)
            p = l.producto
            frac_real = datos["fraccion_cinetica"] * 1.12 + 0.015 * datos["horas_fuera_rango"] + 0.01 * datos["horas_acopio_sobre_6"]
            restante = max(0.3, p.vida_util_ref_dias * (1 - frac_real) + self.rng.gauss(0, 0.5))
            fin = t0 + timedelta(days=restante)
            m.EnsayoVidaUtil.objects.create(lote=l, inicio=t0, fin_falla=fin if fin < timezone.now() else None,
                                            caracteristicas=datos)

    def _resumen(self):
        self.stdout.write(self.style.SUCCESS("\nDatos de demostración cargados (SINTÉTICOS, solo para pruebas)."))
        self.stdout.write("Usuarios: admin/admin123 · responsable/responsable123 (aprueba despachos) · operador/operador123")
        self.stdout.write("Tokens de API (también en la Administración → Tokens de API):")
        for n, c in self.tokens.items():
            self.stdout.write(f"  {n:20s} {c}")
        self.stdout.write(f"Lotes: {m.Lote.objects.count()} · Lecturas: {m.LecturaTemperatura.objects.count()} · "
                          f"Despachos: {m.Despacho.objects.count()} · Propuestas: {m.PropuestaAgente.objects.count()}")
        self.stdout.write(self.style.WARNING("Recuerde: E1, SUS y la línea base deben medirse con usuarios reales."))
