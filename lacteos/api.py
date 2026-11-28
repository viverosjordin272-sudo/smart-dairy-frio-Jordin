"""
API REST del módulo (JSON). Autenticación: ``Authorization: Token <clave>``.

Alcances por consumidor (mínimo privilegio):
  sensores    → Node-RED / ESP32: POST /api/lecturas/
  integracion → Odoo, n8n, centro experimental: pedidos y entregas de leche
  lectura     → consultas de lotes, trazabilidad, alertas, KPI
  agente      → herramientas del agente (lectura + crear propuesta pendiente)
  analitica   → exportaciones CSV para Power BI
"""
import csv
import json
from datetime import datetime

from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from core.auditoria import registrar
from core.seguridad import requiere_alcance

from . import agente, contratos, servicios
from . import models as m


def _json(request):
    try:
        return json.loads(request.body or b"{}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido: {exc}") from exc


def _error(msg, status=400):
    return JsonResponse({"error": str(msg)}, status=status)


@require_GET
def salud(request):
    return JsonResponse({"estado": "ok", "hora": timezone.now().isoformat(), "modulo": "lacteos"})


# --------------------------------------------------------------------------- sensores
CLAVES_SENSOR = ("sensor", "device", "dispositivo", "deviceName", "id")
CLAVES_TEMP = ("t", "temperatura", "temperature", "temp", "value")
CLAVES_HUM = ("h", "humedad", "humidity", "hum")
CLAVES_TS = ("ts", "timestamp", "fecha_hora", "time")


def _primero(d, claves):
    for c in claves:
        if d.get(c) not in (None, ""):
            return d[c]
    return None


def normalizar_lectura(it: dict) -> dict:
    """Unifica los nombres de campo de distintas fuentes (ESP32, Node-RED, Vento)."""
    sensor = _primero(it, CLAVES_SENSOR)
    temp = _primero(it, CLAVES_TEMP)
    if sensor is None or temp is None:
        raise KeyError("Se requieren 'sensor' (o 'device') y 't' (o 'temperature')")
    ts = _primero(it, CLAVES_TS)
    if isinstance(ts, (int, float)):  # epoch en s o ms
        ts = datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts, tz=timezone.get_current_timezone())
    elif ts:
        ts = parse_datetime(str(ts))
    hum = _primero(it, CLAVES_HUM)
    return {"sensor": str(sensor), "t": float(temp), "h": float(hum) if hum is not None else None, "ts": ts}


@require_POST
@requiere_alcance("sensores")
def lecturas(request):
    """Acepta un objeto o una lista. Formatos admitidos (Node-RED, ESP32, Vento):
    {"sensor": "CAM-01", "t": 4.3, "h": 81, "ts": "ISO8601"}
    {"device": "smart-dairy-frio", "temperature": 4.3, "humidity": 81}"""
    try:
        datos = _json(request)
    except ValueError as exc:
        return _error(exc)
    items = datos if isinstance(datos, list) else [datos]
    ok, errores = 0, []
    for it in items:
        try:
            l = normalizar_lectura(it)
            servicios.registrar_lectura(l["sensor"], l["t"], l["ts"], l["h"])
            ok += 1
        except m.Sensor.DoesNotExist:
            errores.append({"item": it, "error": "sensor no registrado"})
        except (KeyError, TypeError, ValueError) as exc:
            errores.append({"item": it, "error": str(exc)})
    return JsonResponse({"registradas": ok, "errores": errores}, status=201 if ok else 400)


# --------------------------------------------------------------------------- contratos
@require_POST
@requiere_alcance("integracion")
def contrato_entrega_leche(request):
    """Contrato «leche del centro → planta» (ver contratos/leche_centro_planta.schema.json)."""
    try:
        datos = _json(request)
        entrega = contratos.recibir_entrega_leche(datos)
    except (ValueError, KeyError) as exc:
        registrar(request.actor, request.tipo_actor, "contrato_entrega_leche", "", {"error": str(exc)}, "error")
        return _error(exc)
    registrar(request.actor, request.tipo_actor, "contrato_entrega_leche", entrega.codigo, {"litros": entrega.litros})
    return JsonResponse({"entrega": entrega.codigo, "estado": entrega.estado}, status=201)


@require_GET
@requiere_alcance("lectura")
def contrato_despacho(request, codigo):
    d = get_object_or_404(m.Despacho, codigo=codigo)
    return JsonResponse(servicios.contrato_despacho(d), json_dumps_params={"ensure_ascii": False})


# --------------------------------------------------------------------------- lotes
def _lote_json(l):
    return {"codigo": l.codigo, "producto": l.producto.codigo, "fecha_elaboracion": l.fecha_elaboracion.isoformat(),
            "vencimiento_nominal": str(l.vencimiento_nominal), "vida_restante_dias": l.vida_restante_dias,
            "vencimiento_dinamico": l.vencimiento_dinamico.isoformat() if l.vencimiento_dinamico else None,
            "metodo_vida": l.metodo_vida, "estado": l.estado, "stock": l.stock,
            "url_procedencia": l.url_procedencia}


@require_GET
@requiere_alcance("lectura")
def lotes(request):
    qs = m.Lote.objects.select_related("producto")
    if request.GET.get("con_stock"):
        qs = servicios.lotes_con_stock()
    if request.GET.get("producto"):
        qs = qs.filter(producto__codigo=request.GET["producto"])
    return JsonResponse({"lotes": [_lote_json(l) for l in qs[:500]]})


@require_GET
@requiere_alcance("lectura")
def lote_detalle(request, codigo):
    return JsonResponse(_lote_json(get_object_or_404(m.Lote, codigo=codigo)))


@require_GET
@requiere_alcance("lectura")
def lote_trazabilidad(request, codigo):
    lote = get_object_or_404(m.Lote, codigo=codigo)
    return JsonResponse(servicios.trazabilidad(lote), json_dumps_params={"ensure_ascii": False})


# --------------------------------------------------------------------------- agente
@require_GET
@requiere_alcance("agente")
def agente_inventario(request):
    try:
        return JsonResponse({"lotes": agente.herramienta_inventario_fefo(request.GET["producto"])})
    except (KeyError, m.Producto.DoesNotExist):
        return _error("Indique ?producto=<código> válido")


@require_GET
@requiere_alcance("agente")
def agente_pedidos(request):
    return JsonResponse({"pedidos": agente.herramienta_pedidos_pendientes()})


@require_POST
@requiere_alcance("agente")
def agente_proponer(request):
    try:
        datos = _json(request)
        pedido = m.Pedido.objects.get(codigo=datos["pedido"])
        p = agente.generar_propuesta(pedido, usar_llm=datos.get("usar_llm"))
    except (KeyError, m.Pedido.DoesNotExist):
        return _error("Indique un pedido existente: {\"pedido\": \"PD-...\"}")
    except ValueError as exc:
        return _error(exc)
    return JsonResponse({"propuesta": p.codigo, "estado": p.estado, "lineas": p.lineas,
                         "bloqueadas": p.acciones_bloqueadas, "faltantes": p.faltantes,
                         "nota": "Requiere aprobación humana en /propuestas/"}, status=201)


# --------------------------------------------------------------------------- pedidos (Odoo / n8n)
@require_POST
@requiere_alcance("integracion")
@transaction.atomic
def crear_pedido(request):
    """{"cliente": "CLI-TIENDA", "canal": "ecommerce", "referencia": "S00012",
        "fecha_requerida": "ISO", "lineas": [{"producto": "LP1L", "cantidad": 20}]}"""
    try:
        d = _json(request)
        cliente = m.Cliente.objects.get(codigo=d["cliente"])
        p = m.Pedido.objects.create(cliente=cliente, canal=d.get("canal", "directo"),
                                    referencia_externa=d.get("referencia", ""),
                                    fecha_requerida=parse_datetime(d["fecha_requerida"]) if d.get("fecha_requerida") else None)
        for ln in d["lineas"]:
            m.PedidoLinea.objects.create(pedido=p, producto=m.Producto.objects.get(codigo=ln["producto"]),
                                         cantidad=int(ln["cantidad"]))
    except (KeyError, ValueError, m.Cliente.DoesNotExist, m.Producto.DoesNotExist) as exc:
        transaction.set_rollback(True)
        return _error(f"Pedido inválido: {exc}")
    registrar(request.actor, request.tipo_actor, "crear_pedido", p.codigo, d)
    return JsonResponse({"pedido": p.codigo}, status=201)


# --------------------------------------------------------------------------- alertas (n8n)
@require_GET
@requiere_alcance("lectura")
def alertas(request):
    qs = m.Alerta.objects.select_related("lote", "sensor")
    if request.GET.get("abiertas"):
        qs = qs.filter(atendida=False)
    if request.GET.get("no_notificadas"):
        qs = qs.filter(notificada=False)
    return JsonResponse({"alertas": [{
        "id": a.id, "tipo": a.tipo, "nivel": a.nivel, "mensaje": a.mensaje, "fecha": a.fecha.isoformat(),
        "lote": a.lote.codigo if a.lote else None, "sensor": a.sensor.codigo if a.sensor else None,
    } for a in qs[:200]]}, json_dumps_params={"ensure_ascii": False})


@require_http_methods(["POST"])
@requiere_alcance("integracion")
def alerta_notificada(request, pk):
    m.Alerta.objects.filter(pk=pk).update(notificada=True)
    return JsonResponse({"id": pk, "notificada": True})


@require_GET
@requiere_alcance("lectura")
def kpis(request):
    return JsonResponse(servicios.kpis(int(request.GET.get("dias", 30))), json_dumps_params={"ensure_ascii": False})


# --------------------------------------------------------------------------- exportación Power BI
EXPORTABLES = {
    "entregas": (m.EntregaLeche, ["codigo", "proveedor__nombre", "proveedor__tipo", "fecha_hora_llegada",
                                  "fecha_hora_fin_recepcion", "litros", "temperatura_llegada", "estado"]),
    "ordenos": (m.Ordeno, ["id", "animal__codigo", "fecha_hora", "turno", "litros"]),
    "lotes": (m.Lote, ["codigo", "producto__codigo", "producto__tipo", "fecha_elaboracion", "cantidad_producida",
                       "unidades_merma_proceso", "estado", "vencimiento_nominal", "vida_restante_dias",
                       "vencimiento_dinamico", "horas_equivalentes", "metodo_vida"]),
    "consumos": (m.ConsumoLeche, ["lote__codigo", "entrega__codigo", "litros"]),
    "lecturas": (m.LecturaTemperatura, ["sensor__codigo", "sensor__ubicacion", "fecha_hora", "temperatura",
                                        "humedad", "fuera_rango"]),
    "movimientos": (m.MovimientoInventario, ["lote__codigo", "lote__producto__codigo", "fecha", "tipo", "cantidad",
                                             "referencia"]),
    "despachos": (m.Despacho, ["codigo", "cliente__codigo", "cliente__tipo", "politica", "origen_decision",
                               "fecha_programada", "fecha_salida", "fecha_entrega", "estado", "km", "costo",
                               "co2_kg", "temp_max_transito", "a_tiempo"]),
    "despacho_lineas": (m.DespachoLinea, ["despacho__codigo", "lote__codigo", "cantidad", "vida_restante_dias"]),
    "pedidos": (m.Pedido, ["codigo", "cliente__codigo", "canal", "fecha", "fecha_requerida", "estado"]),
    "alertas": (m.Alerta, ["id", "tipo", "nivel", "fecha", "sensor__codigo", "lote__codigo", "atendida"]),
    "conteos": (m.ConteoFisico, ["fecha", "lote__codigo", "cantidad_sistema", "cantidad_fisica"]),
    "reclamos": (m.Reclamo, ["codigo", "cliente__codigo", "lote__codigo", "fecha", "tipo", "cantidad", "abierto"]),
    "simulacros": (m.SimulacroRastreo, ["fecha", "lote__codigo", "metodo", "minutos", "origen_completo"]),
    "propuestas": (m.PropuestaAgente, ["codigo", "pedido__codigo", "fecha", "estado", "generado_por",
                                       "tiempo_generacion_s", "correcta"]),
    "sus": (m.EvaluacionSUS, ["fecha", "participante", "rol", "puntaje"]),
}


def _valor(v):
    if isinstance(v, datetime):
        return timezone.localtime(v).strftime("%Y-%m-%d %H:%M:%S") if timezone.is_aware(v) else v.isoformat()
    return v


def escribir_csv(destino, tabla):
    modelo, campos = EXPORTABLES[tabla]
    w = csv.writer(destino)
    w.writerow([c.replace("__", "_") for c in campos])
    for fila in modelo.objects.values_list(*campos).iterator():
        w.writerow([_valor(v) for v in fila])


@require_GET
@requiere_alcance("analitica")
def exportar(request, tabla):
    if tabla not in EXPORTABLES:
        return _error(f"Tablas disponibles: {', '.join(EXPORTABLES)}", 404)
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{tabla}.csv"'
    resp.write("﻿")  # BOM para que Excel/Power BI detecten UTF-8
    escribir_csv(resp, tabla)
    return resp
