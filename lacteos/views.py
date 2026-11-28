"""Vistas web internas (requieren inicio de sesión)."""
import json
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import TruncDate
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.http import require_POST

from core.auditoria import registrar
from core.models import RegistroAuditoria

from . import agente, chatbot, forms, servicios
from . import models as m
from .nucleo import calidad, fefo
from .nucleo.estadistica import welch
from .nucleo.simulacion import LoteSim, PedidoSim, comparar


def _tabla(request, titulo, columnas, filas, boton=None, subtitulo=""):
    return render(request, "lacteos/lista.html", {"titulo": titulo, "columnas": columnas, "filas": filas,
                                                   "boton": boton, "subtitulo": subtitulo})


def _formulario(request, titulo, form, ayuda=""):
    return render(request, "lacteos/form.html", {"titulo": titulo, "form": form, "ayuda": ayuda})


# =============================================================================
# Tablero
# =============================================================================
@login_required
def tablero(request):
    k = servicios.kpis(30)
    ahora = timezone.now()
    series = {}
    for s in m.Sensor.objects.filter(ubicacion__in=["camara", "tanque"]):
        qs = s.lecturas.filter(fecha_hora__gte=ahora - timedelta(hours=48)).order_by("fecha_hora")
        series[s.nombre] = [{"x": timezone.localtime(l.fecha_hora).strftime("%Y-%m-%d %H:%M"), "y": l.temperatura}
                            for l in qs]
    litros = (m.EntregaLeche.objects.filter(fecha_hora_llegada__gte=ahora - timedelta(days=30))
              .annotate(dia=TruncDate("fecha_hora_llegada")).values("dia").annotate(l=Sum("litros")).order_by("dia"))
    return render(request, "lacteos/tablero.html", {
        "k": k,
        "alertas": m.Alerta.objects.filter(atendida=False)[:6],
        "riesgo": [l for l in servicios.lotes_con_stock() if l.semaforo in ("danger", "warning", "dark")][:8],
        "sensores": m.Sensor.objects.filter(activo=True),
        "series": json.dumps(series),
        "litros": json.dumps([{"x": str(x["dia"]), "y": round(x["l"], 1)} for x in litros]),
    })


# =============================================================================
# 1-2. Abastecimiento y recepción
# =============================================================================
@login_required
def ordenos(request):
    form = forms.OrdenoForm(request.POST or None, initial={"fecha_hora": timezone.localtime()})
    if request.method == "POST" and form.is_valid():
        o = form.save(commit=False)
        o.registrado_por = request.user
        o.save()
        messages.success(request, f"Ordeño registrado: {o}")
        return redirect("lacteos:ordenos")
    filas = [[timezone.localtime(o.fecha_hora).strftime("%d/%m %H:%M"), o.animal, o.get_turno_display(),
              f"{o.litros:.1f}", ", ".join(e.codigo for e in o.entregas.all()) or "—"]
             for o in m.Ordeno.objects.select_related("animal").prefetch_related("entregas")[:100]]
    return render(request, "lacteos/ordenos.html", {"form": form, "filas": filas})


@login_required
def entregas(request):
    filas = []
    for e in m.EntregaLeche.objects.select_related("proveedor")[:100]:
        color = {"aceptada": "success", "rechazada": "danger"}.get(e.estado, "warning")
        filas.append([format_html('<a href="/entregas/{}/">{}</a>', e.pk, e.codigo), e.proveedor,
                      timezone.localtime(e.fecha_hora_llegada).strftime("%d/%m %H:%M"), f"{e.litros:.0f}",
                      e.temperatura_llegada, e.tiempo_recepcion_min,
                      format_html('<span class="badge text-bg-{}">{}</span>', color, e.get_estado_display()),
                      f"{e.litros_disponibles:.0f}"])
    return _tabla(request, "Entregas de leche (acopio)",
                  ["Código", "Proveedor", "Llegada", "Litros", "T llegada °C", "Recepción (min)", "Estado", "L disp."],
                  filas, boton=("Recepción guiada", "/guia/recepcion/"))


@login_required
def entrega_detalle(request, pk):
    e = get_object_or_404(m.EntregaLeche, pk=pk)
    form = forms.AnalisisEntregaForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        a = form.save(commit=False)
        a.entrega = e
        ev = calidad.evaluar({**form.cleaned_data, "temperatura_llegada": e.temperatura_llegada})
        a.aprobado = ev["decision"] != "rechazar"
        a.save()
        messages.info(request, f"Análisis registrado. Recomendación: {ev['decision']}")
        return redirect("lacteos:entrega", pk=pk)
    return render(request, "lacteos/entrega.html", {"e": e, "form": form})


@login_required
@require_POST
def entrega_decidir(request, pk):
    e = get_object_or_404(m.EntregaLeche, pk=pk)
    decision = request.POST.get("decision")
    e.estado = "aceptada" if decision == "aceptar" else "rechazada"
    e.motivo_rechazo = request.POST.get("motivo", "")[:200]
    e.fecha_hora_fin_recepcion = timezone.now()
    e.save()
    if e.estado == "rechazada":
        servicios._alerta_unica(m.Alerta.Tipo.CALIDAD, m.Alerta.Nivel.ADVERTENCIA,
                                f"Entrega {e.codigo} rechazada: {e.motivo_rechazo}")
    registrar(request.user.username, "usuario", f"entrega_{e.estado}", e.codigo, {"motivo": e.motivo_rechazo})
    messages.success(request, f"Entrega {e.codigo} {e.get_estado_display().lower()}")
    return redirect("lacteos:entregas")


# =============================================================================
# 3. Producción
# =============================================================================
@login_required
def lotes(request):
    form = forms.LoteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        restante = d["litros_usados"]
        consumos = []
        for e in sorted(d["entregas"], key=lambda x: x.fecha_hora_llegada):
            toma = min(restante, e.litros_disponibles)
            if toma > 0:
                consumos.append((e, toma))
                restante -= toma
        lote = servicios.crear_lote(d["producto"], d["cantidad_producida"], consumos, d["fecha_elaboracion"],
                                    d.get("orden"), d["unidades_merma_proceso"], usuario=request.user)
        servicios.recalcular_vida_lote(lote)
        registrar(request.user.username, "usuario", "crear_lote", lote.codigo)
        messages.success(request, f"Lote {lote.codigo} creado con su QR GS1")
        return redirect("lacteos:lote", codigo=lote.codigo)
    lista = m.Lote.objects.select_related("producto").annotate(st=Sum("movimientos__cantidad"))[:80]
    ordenes = m.OrdenProduccion.objects.select_related("producto")[:20]
    return render(request, "lacteos/lotes.html", {"form": form, "lotes": lista, "ordenes": ordenes})


@login_required
def orden_nueva(request):
    form = forms.OrdenProduccionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        o = form.save(commit=False)
        o.creado_por = request.user
        o.save()
        messages.success(request, f"Orden {o.codigo} creada")
        return redirect("lacteos:lotes")
    return _formulario(request, "Nueva orden de producción", form)


@login_required
def lote_detalle(request, codigo):
    lote = get_object_or_404(m.Lote.objects.select_related("producto"), codigo=codigo)
    if request.GET.get("recalcular"):
        servicios.recalcular_vida_lote(lote)
    tr = servicios.trazabilidad(lote)
    serie = []
    for e in lote.etapas.filter(sensor__isnull=False).select_related("sensor"):
        fin = e.fin or timezone.now()
        for l in e.sensor.lecturas.filter(fecha_hora__range=(e.inicio, fin)).order_by("fecha_hora")[:3000]:
            serie.append({"x": timezone.localtime(l.fecha_hora).strftime("%Y-%m-%d %H:%M"), "y": l.temperatura,
                          "etapa": e.etapa})
    return render(request, "lacteos/lote.html", {"lote": lote, "tr": tr, "serie": json.dumps(serie),
                                                  "movimientos": lote.movimientos.all()[:50]})


@login_required
def etiqueta(request, codigo):
    lote = get_object_or_404(m.Lote, codigo=codigo)
    return render(request, "lacteos/etiqueta.html", {"lote": lote, "n": range(int(request.GET.get("n", 6)))})


# =============================================================================
# Trazabilidad y E1
# =============================================================================
@login_required
def trazabilidad(request):
    q = request.GET.get("q", "").strip()
    tr, lote = None, None
    if q:
        lote = m.Lote.objects.filter(codigo__iexact=q).first()
        if not lote and "/10/" in q:  # se escaneó la URL GS1 Digital Link
            lote = m.Lote.objects.filter(codigo=q.split("/10/")[1].split("?")[0].strip("/")).first()
        if lote:
            tr = servicios.trazabilidad(lote)
        else:
            messages.warning(request, f"No se encontró el lote «{q}»")
    form = forms.SimulacroForm(request.POST or None, initial={"metodo": "aplicativo", "lote": lote})
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Simulacro de rastreo (E1) registrado")
        return redirect("lacteos:trazabilidad")
    return render(request, "lacteos/trazabilidad.html", {"q": q, "tr": tr, "lote": lote, "form": form})


# =============================================================================
# 4. Almacenamiento e inventario
# =============================================================================
@login_required
def inventario(request):
    politica = request.GET.get("politica", fefo.FEFO_DINAMICO)
    productos = []
    for p in m.Producto.objects.filter(activo=True):
        ranking = servicios.ranking(p, politica) if politica in fefo.POLITICAS else []
        lotes_map = {l.codigo: l for l in servicios.lotes_con_stock(p)}
        productos.append({"p": p, "filas": [(i + 1, lotes_map[r.codigo]) for i, r in enumerate(ranking)]})
    conteo = forms.ConteoForm(prefix="c")
    merma = forms.MermaForm(prefix="m")
    if request.method == "POST":
        if "c-lote" in request.POST:
            conteo = forms.ConteoForm(request.POST, prefix="c")
            if conteo.is_valid():
                lote, fis = conteo.cleaned_data["lote"], conteo.cleaned_data["cantidad_fisica"]
                sis = lote.stock
                m.ConteoFisico.objects.create(lote=lote, cantidad_sistema=sis, cantidad_fisica=fis, usuario=request.user)
                if fis != sis:
                    m.MovimientoInventario.objects.create(lote=lote, tipo="ajuste", cantidad=fis - sis,
                                                          referencia="Conteo físico", usuario=request.user)
                messages.success(request, f"Conteo registrado (sistema {sis}, físico {fis})")
                return redirect(request.get_full_path())
        else:
            merma = forms.MermaForm(request.POST, prefix="m")
            if merma.is_valid():
                servicios.registrar_merma(merma.cleaned_data["lote"], merma.cleaned_data["cantidad"],
                                          merma.cleaned_data["motivo"], request.user)
                messages.success(request, "Merma registrada en el kárdex")
                return redirect(request.get_full_path())
    return render(request, "lacteos/inventario.html", {"productos": productos, "politica": politica,
                                                        "politicas": fefo.POLITICAS, "conteo": conteo,
                                                        "merma": merma})


@login_required
def recalcular(request):
    n = servicios.recalcular_todos()
    messages.success(request, f"Vida útil dinámica recalculada en {n} lotes")
    return redirect(request.GET.get("next", "lacteos:inventario"))


# =============================================================================
# Sensores
# =============================================================================
@login_required
def sensores(request):
    ahora = timezone.now()
    datos = []
    for s in m.Sensor.objects.all():
        qs = s.lecturas.filter(fecha_hora__gte=ahora - timedelta(hours=24))
        agg = qs.aggregate(prom=Avg("temperatura"), n=Count("id"))
        esperadas = 24 * 60 / s.intervalo_min
        datos.append({"s": s, "prom": agg["prom"], "n": agg["n"],
                      "disponibilidad": min(100, round(100 * agg["n"] / esperadas, 1)) if esperadas else None,
                      "fuera": qs.filter(fuera_rango=True).count(),
                      "serie": json.dumps([{"x": timezone.localtime(l.fecha_hora).strftime("%H:%M"), "y": l.temperatura}
                                           for l in qs.order_by("fecha_hora")])})
    return render(request, "lacteos/sensores.html", {"datos": datos})


# =============================================================================
# 5. Pedidos, agente y despacho
# =============================================================================
@login_required
def pedidos(request):
    form = forms.PedidoForm(request.POST or None)
    formset = forms.LineasPedidoFormSet(request.POST or None)
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        with transaction.atomic():
            p = form.save()
            formset.instance = p
            formset.save()
        messages.success(request, f"Pedido {p.codigo} creado")
        return redirect("lacteos:pedidos")
    lista = m.Pedido.objects.select_related("cliente").prefetch_related("lineas__producto")[:60]
    return render(request, "lacteos/pedidos.html", {"form": form, "formset": formset, "pedidos": lista})


@login_required
@require_POST
def pedido_proponer(request, codigo):
    pedido = get_object_or_404(m.Pedido, codigo=codigo)
    try:
        p = agente.generar_propuesta(pedido)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("lacteos:pedidos")
    return redirect("lacteos:propuesta", codigo=p.codigo)


@login_required
def pedido_manual(request, codigo):
    """Despacho de la práctica actual (línea base): FIFO elegido por el operador."""
    pedido = get_object_or_404(m.Pedido, codigo=codigo)
    form = forms.DespachoManualForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        lineas = []
        for pl in pedido.lineas.select_related("producto"):
            r = fefo.asignar(servicios.disponibles_para(pl.producto), pl.cantidad, fefo.FIFO)
            lineas += [{"lote": a.lote, "cantidad": a.cantidad} for a in r.asignaciones]
        try:
            d = servicios.ejecutar_despacho(pedido.cliente, lineas, request.user, pedido,
                                            form.cleaned_data["vehiculo"], "fifo", "operador",
                                            tiempo_planificacion_min=form.cleaned_data["tiempo_planificacion_min"],
                                            km=form.cleaned_data["km"])
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("lacteos:pedidos")
        messages.success(request, f"Despacho {d.codigo} creado por FIFO (línea base)")
        return redirect("lacteos:despacho", codigo=d.codigo)
    return _formulario(request, f"Despacho manual FIFO del pedido {pedido.codigo}", form,
                       "Reproduce la práctica actual para comparar en E2/E3.")


@login_required
def propuestas(request):
    filas = []
    for p in m.PropuestaAgente.objects.select_related("pedido__cliente")[:80]:
        color = {"pendiente": "warning", "aprobada": "success", "rechazada": "secondary"}[p.estado]
        filas.append([format_html('<a href="/propuestas/{}/">{}</a>', p.codigo, p.codigo), p.pedido.codigo, p.pedido.cliente,
                      timezone.localtime(p.fecha).strftime("%d/%m %H:%M"), p.generado_por, len(p.lineas),
                      len(p.acciones_bloqueadas), format_html('<span class="badge text-bg-{}">{}</span>', color, p.get_estado_display()),
                      {True: "✔", False: "✖", None: "—"}[p.correcta]])
    return _tabla(request, "Propuestas del agente de despacho",
                  ["Código", "Pedido", "Cliente", "Fecha", "Origen", "Líneas", "Bloqueadas", "Estado", "Correcta"],
                  filas, subtitulo="El agente propone; solo una persona autorizada aprueba (F9).")


@login_required
def propuesta_detalle(request, codigo):
    p = get_object_or_404(m.PropuestaAgente, codigo=codigo)
    form = forms.AprobacionForm(request.POST or None)
    if request.method == "POST":
        if "rechazar" in request.POST:
            agente.rechazar(p, request.user, request.POST.get("comentario", ""))
            messages.info(request, "Propuesta rechazada")
            return redirect("lacteos:propuestas")
        if form.is_valid():
            try:
                d = agente.aprobar(p, request.user, form.cleaned_data["vehiculo"], form.cleaned_data["correcta"],
                                   form.cleaned_data["comentario"], form.cleaned_data["km"])
            except (PermissionError, ValueError) as exc:
                messages.error(request, str(exc))
                return redirect("lacteos:propuesta", codigo=codigo)
            messages.success(request, f"Despacho {d.codigo} creado")
            return redirect("lacteos:despacho", codigo=d.codigo)
    auditoria = RegistroAuditoria.objects.filter(objeto=p.codigo)
    return render(request, "lacteos/propuesta.html", {"p": p, "form": form, "auditoria": auditoria})


@login_required
def despachos(request):
    filas = []
    for d in m.Despacho.objects.select_related("cliente", "vehiculo")[:80]:
        filas.append([format_html('<a href="/despachos/{}/">{}</a>', d.codigo, d.codigo), d.cliente,
                      timezone.localtime(d.fecha_programada).strftime("%d/%m %H:%M"), d.politica.upper(),
                      d.get_origen_decision_display(), d.unidades, d.km, d.costo, d.co2_kg, d.temp_max_transito,
                      {True: "✔", False: "✖", None: "—"}[d.a_tiempo], d.get_estado_display()])
    return _tabla(request, "Despachos y transporte",
                  ["Código", "Cliente", "Programado", "Política", "Decisión", "Unid.", "km", "Costo $", "CO₂ kg",
                   "T máx °C", "A tiempo", "Estado"], filas)


@login_required
def despacho_detalle(request, codigo):
    d = get_object_or_404(m.Despacho, codigo=codigo)
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "salir" and d.estado == "programado":
            servicios.iniciar_transito(d)
        elif accion == "entregar" and d.estado == "en_ruta":
            servicios.cerrar_entrega(d)
        elif accion == "contrato":
            servicios.enviar_contrato_cedi(d)
        return redirect("lacteos:despacho", codigo=codigo)
    puntos = [[p.latitud, p.longitud] for p in d.puntos.all()]
    return render(request, "lacteos/despacho.html", {
        "d": d, "puntos": json.dumps(puntos), "contrato": json.dumps(servicios.contrato_despacho(d), indent=2,
                                                                       ensure_ascii=False),
        "planta": settings.PLANTA})


# =============================================================================
# 7. Alertas, reclamos y retiros
# =============================================================================
@login_required
def alertas(request):
    if request.method == "POST":
        m.Alerta.objects.filter(pk=request.POST.get("id")).update(atendida=True, atendida_por=request.user,
                                                                   fecha_atencion=timezone.now())
        return redirect("lacteos:alertas")
    return render(request, "lacteos/alertas.html", {"alertas": m.Alerta.objects.select_related("lote", "sensor")[:150]})


@login_required
def reclamos(request):
    form = forms.ReclamoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        r = form.save()
        if r.tipo == "devolucion" and r.lote and r.cantidad:
            m.MovimientoInventario.objects.create(lote=r.lote, tipo="devolucion", cantidad=r.cantidad,
                                                  referencia=r.codigo, usuario=request.user)
            servicios.registrar_merma(r.lote, r.cantidad, f"Devolución {r.codigo}", request.user)
        messages.success(request, f"{r.get_tipo_display()} {r.codigo} registrado")
        return redirect("lacteos:reclamos")
    filas = [[r.codigo, timezone.localtime(r.fecha).strftime("%d/%m"), r.cliente, r.lote, r.get_tipo_display(),
              r.motivo, r.cantidad, "Abierto" if r.abierto else "Cerrado"] for r in m.Reclamo.objects.all()[:80]]
    return render(request, "lacteos/reclamos.html", {"form": form, "filas": filas,
                                                     "retiros": m.RetiroLote.objects.select_related("lote")[:30]})


# =============================================================================
# Mapa (GIS)
# =============================================================================
@login_required
def mapa(request):
    capas = {
        "planta": settings.PLANTA,
        "proveedores": [{"n": p.nombre, "t": p.get_tipo_display(), "lat": p.latitud, "lon": p.longitud}
                        for p in m.Proveedor.objects.exclude(latitud=None)],
        "potreros": [{"n": p.nombre, "lat": p.latitud, "lon": p.longitud, "a": p.area_ha}
                     for p in m.Potrero.objects.exclude(latitud=None)],
        "clientes": [{"n": c.nombre, "t": c.get_tipo_display(), "lat": c.latitud, "lon": c.longitud}
                     for c in m.Cliente.objects.exclude(latitud=None)],
        "rutas": [[[p.latitud, p.longitud] for p in d.puntos.all()]
                  for d in m.Despacho.objects.filter(puntos__isnull=False).distinct()[:15]],
    }
    return render(request, "lacteos/mapa.html", {"capas": json.dumps(capas)})


# =============================================================================
# Analítica y experimentos
# =============================================================================
@login_required
def analitica(request):
    dias = int(request.GET.get("dias", 30))
    desde = timezone.now() - timedelta(days=dias)
    por_dia = lambda qs, campo, valor: [  # noqa: E731
        {"x": str(r["d"]), "y": round(r["v"] or 0, 2)}
        for r in qs.annotate(d=TruncDate(campo)).values("d").annotate(v=valor).order_by("d")]
    merma = por_dia(m.MovimientoInventario.objects.filter(fecha__gte=desde, tipo="merma"), "fecha", -Sum("cantidad"))
    produccion = por_dia(m.Lote.objects.filter(fecha_elaboracion__gte=desde), "fecha_elaboracion",
                         Sum("cantidad_producida"))
    vida_cliente = list(m.DespachoLinea.objects.filter(despacho__fecha_programada__gte=desde)
                        .values("despacho__politica").annotate(v=Avg("vida_restante_dias"), u=Sum("cantidad")))
    por_proveedor = list(m.EntregaLeche.objects.filter(fecha_hora_llegada__gte=desde)
                         .values("proveedor__nombre").annotate(l=Sum("litros")).order_by("-l"))
    return render(request, "lacteos/analitica.html", {
        "k": servicios.kpis(dias), "dias": dias,
        "merma": json.dumps(merma), "produccion": json.dumps(produccion),
        "vida_cliente": json.dumps(vida_cliente, default=float), "por_proveedor": json.dumps(por_proveedor),
        "tablas": ["entregas", "ordenos", "lotes", "consumos", "lecturas", "movimientos", "despachos",
                   "despacho_lineas", "pedidos", "alertas", "conteos", "reclamos", "simulacros", "propuestas", "sus"],
    })


def datos_simulacion_e2(dias=28):
    """Arma los lotes y la demanda reales para la simulación de políticas (E2)."""
    desde = timezone.now() - timedelta(days=dias)
    base = timezone.localtime(desde).date()
    lotes = []
    for l in m.Lote.objects.filter(fecha_elaboracion__gte=desde).select_related("producto"):
        dia = (timezone.localtime(l.fecha_elaboracion).date() - base).days
        # vida total estimada = días transcurridos hasta el cálculo + vida restante
        if l.vida_restante_dias is None or not l.ultimo_calculo:
            continue
        transcurrido = (l.ultimo_calculo - l.fecha_elaboracion).total_seconds() / 86400
        lotes.append(LoteSim(l.codigo, l.producto.codigo, dia, l.cantidad_producida - l.unidades_merma_proceso,
                             l.producto.vida_util_ref_dias, transcurrido + l.vida_restante_dias))
    pedidos = []
    for pl in m.PedidoLinea.objects.filter(pedido__fecha__gte=desde).select_related("pedido__cliente", "producto"):
        dia = (timezone.localtime(pl.pedido.fecha).date() - base).days
        pedidos.append(PedidoSim(dia, pl.producto.codigo, pl.cantidad, pl.pedido.cliente.vida_min_requerida_dias))
    return lotes, pedidos


@login_required
def experimentos(request):
    # E1
    papel = list(m.SimulacroRastreo.objects.filter(metodo="papel").values_list("minutos", flat=True))
    app = list(m.SimulacroRastreo.objects.filter(metodo="aplicativo").values_list("minutos", flat=True))
    comp = lambda met: m.SimulacroRastreo.objects.filter(metodo=met).aggregate(  # noqa: E731
        n=Count("id"), c=Count("id", filter=Q(origen_completo=True)))
    e1 = {"t": welch(papel, app), "papel": comp("papel"), "app": comp("aplicativo")}
    # E2
    error = float(request.GET.get("error", 0) or 0)
    lotes_sim, pedidos_sim = datos_simulacion_e2(int(request.GET.get("dias", 28)))
    e2 = comparar(lotes_sim, pedidos_sim, error) if lotes_sim else []
    # E3
    props = m.PropuestaAgente.objects.all()
    revisadas = props.exclude(correcta=None)
    e3 = {
        "total": props.count(),
        "aprobadas": props.filter(estado="aprobada").count(),
        "rechazadas": props.filter(estado="rechazada").count(),
        "correctas_pct": round(100 * revisadas.filter(correcta=True).count() / revisadas.count(), 1) if revisadas.exists() else None,
        "bloqueadas": sum(len(p.acciones_bloqueadas) for p in props),
        "t_agente_s": props.aggregate(v=Avg("tiempo_generacion_s"))["v"],
        "t_operador_min": m.Despacho.objects.filter(origen_decision="operador").aggregate(v=Avg("tiempo_planificacion_min"))["v"],
    }
    sus = m.EvaluacionSUS.objects.all()
    form_sus = forms.SUSForm(request.POST or None)
    if request.method == "POST" and form_sus.is_valid():
        resp = [form_sus.cleaned_data[f"p{i}"] for i in range(1, 11)]
        ev = m.EvaluacionSUS.objects.create(participante=form_sus.cleaned_data["participante"],
                                            rol=form_sus.cleaned_data["rol"], respuestas=resp)
        messages.success(request, f"Evaluación SUS registrada: {ev.puntaje:.1f} puntos")
        return redirect("lacteos:experimentos")
    return render(request, "lacteos/experimentos.html", {
        "e1": e1, "e2": e2, "e2_json": json.dumps(e2), "e3": e3, "error": error,
        "sus": sus, "sus_prom": sus.aggregate(v=Avg("puntaje"))["v"], "form_sus": form_sus,
        "n_lotes_sim": len(lotes_sim), "n_pedidos_sim": len(pedidos_sim)})


# =============================================================================
# Chatbot y voz
# =============================================================================
@login_required
def asistente(request):
    return render(request, "lacteos/asistente.html")


@login_required
@require_POST
def asistente_api(request):
    try:
        mensaje = json.loads(request.body or b"{}").get("mensaje", "")
    except json.JSONDecodeError:
        mensaje = ""
    return JsonResponse(chatbot.responder(mensaje, request.user), json_dumps_params={"ensure_ascii": False})


# =============================================================================
# Agentes guiados (asistentes paso a paso con aprobación humana)
# =============================================================================
@login_required
def guia_recepcion(request):
    """Agente guiado de recepción: 1) datos de llegada, 2) análisis, 3) recomendación y decisión humana."""
    paso = int(request.POST.get("paso", request.GET.get("paso", 1)))
    ctx = {"paso": paso}
    if paso == 1:
        form = forms.EntregaForm(request.POST or None, initial={"fecha_hora_llegada": timezone.localtime()})
        if request.method == "POST" and form.is_valid():
            e = form.save(commit=False)
            e.registrado_por = request.user
            e.save()
            form.save_m2m()
            request.session["guia_entrega"] = e.pk
            return redirect("/guia/recepcion/?paso=2")
        ctx["form"] = form
    elif paso == 2:
        e = get_object_or_404(m.EntregaLeche, pk=request.session.get("guia_entrega"))
        form = forms.AnalisisEntregaForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            a = form.save(commit=False)
            a.entrega = e
            ev = calidad.evaluar({**form.cleaned_data, "temperatura_llegada": e.temperatura_llegada})
            a.aprobado = ev["decision"] != "rechazar"
            a.save()
            request.session["guia_eval"] = ev
            return redirect("/guia/recepcion/?paso=3")
        ctx.update(form=form, e=e)
    else:
        e = get_object_or_404(m.EntregaLeche, pk=request.session.get("guia_entrega"))
        ev = request.session.get("guia_eval") or calidad.evaluar({"temperatura_llegada": e.temperatura_llegada})
        ctx.update(e=e, ev=ev)
    return render(request, "lacteos/guia_recepcion.html", ctx)


@login_required
def guia_retiro(request):
    """Agente guiado de retiro de lote: identifica clientes afectados y mide el tiempo de retiro."""
    retiro_id = request.session.get("guia_retiro")
    retiro = m.RetiroLote.objects.filter(pk=retiro_id, cierre__isnull=True).first() if retiro_id else None
    if request.method == "POST":
        if "iniciar" in request.POST:
            form = forms.RetiroForm(request.POST)
            if form.is_valid():
                retiro = form.save()
                lote = retiro.lote
                if not retiro.es_simulacro:
                    lote.estado = m.Lote.Estado.RETIRADO
                    lote.save(update_fields=["estado"])
                servicios._alerta_unica(m.Alerta.Tipo.RETIRO, m.Alerta.Nivel.CRITICA,
                                        f"Retiro {'(simulacro) ' if retiro.es_simulacro else ''}del lote {lote.codigo}",
                                        lote=lote)
                registrar(request.user.username, "usuario", "iniciar_retiro", lote.codigo, {"motivo": retiro.motivo})
                request.session["guia_retiro"] = retiro.pk
                return redirect("lacteos:guia_retiro")
        elif "cerrar" in request.POST and retiro:
            retiro.cierre = timezone.now()
            retiro.unidades_recuperadas = int(request.POST.get("unidades", 0) or 0)
            retiro.save()
            registrar(request.user.username, "usuario", "cerrar_retiro", retiro.lote.codigo,
                      {"minutos": retiro.minutos, "unidades": retiro.unidades_recuperadas})
            request.session.pop("guia_retiro", None)
            messages.success(request, f"Retiro cerrado en {retiro.minutos} minutos")
            return redirect("lacteos:reclamos")
    tr = servicios.trazabilidad(retiro.lote) if retiro else None
    return render(request, "lacteos/guia_retiro.html", {"retiro": retiro, "tr": tr,
                                                        "form": forms.RetiroForm(initial={"es_simulacro": True})})


@login_required
@permission_required("core.view_registroauditoria", raise_exception=True)
def auditoria(request):
    filas = [[timezone.localtime(r.fecha).strftime("%d/%m %H:%M:%S"), r.actor, r.get_tipo_actor_display(), r.accion,
              r.objeto, r.get_resultado_display()] for r in RegistroAuditoria.objects.all()[:200]]
    return _tabla(request, "Registro de auditoría", ["Fecha", "Actor", "Tipo", "Acción", "Objeto", "Resultado"], filas)
