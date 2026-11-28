"""
Chatbot del aplicativo (texto y voz).

Funciona sin servicios externos con un reconocedor de intenciones en español.
Si ANTHROPIC_API_KEY está configurada, las preguntas que no reconoce se envían
a un LLM junto con un resumen de los KPI (solo lectura: el chatbot no ejecuta
acciones; las que modifican datos generan propuestas que una persona aprueba).

Cada respuesta es: {"respuesta": texto, "accion": {"navegar": url} | None, "datos": ...}
"""
from __future__ import annotations

import json
import re
import unicodedata
import urllib.request

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from core.auditoria import registrar

from . import agente, servicios
from . import models as m

PATRON_LOTE = re.compile(r"\b([A-Z0-9]{2,8}-\d{8}-\d{3})\b", re.I)
PATRON_PEDIDO = re.compile(r"\b(PD-\d{8}-\d{3})\b", re.I)

PAGINAS = {
    "tablero": ("lacteos:tablero", ["tablero", "inicio", "dashboard", "panel"]),
    "entregas": ("lacteos:entregas", ["entrega", "acopio", "recepcion"]),
    "ordenos": ("lacteos:ordenos", ["ordeno", "ordenos"]),
    "lotes": ("lacteos:lotes", ["lotes", "produccion"]),
    "inventario": ("lacteos:inventario", ["inventario", "camara", "stock", "kardex"]),
    "pedidos": ("lacteos:pedidos", ["pedidos", "ventas"]),
    "propuestas": ("lacteos:propuestas", ["propuestas", "aprobaciones"]),
    "despachos": ("lacteos:despachos", ["despachos", "transporte", "rutas"]),
    "alertas": ("lacteos:alertas", ["alertas", "alarmas"]),
    "mapa": ("lacteos:mapa", ["mapa", "gis", "potreros"]),
    "sensores": ("lacteos:sensores", ["sensores", "temperaturas", "iot"]),
    "analitica": ("lacteos:analitica", ["analitica", "graficos", "indicadores", "kpi"]),
    "experimentos": ("lacteos:experimentos", ["experimentos", "validacion", "resultados"]),
    "trazabilidad": ("lacteos:trazabilidad", ["trazabilidad", "rastreo", "rastrear"]),
    "recepcion guiada": ("lacteos:guia_recepcion", ["recepcion guiada", "asistente de recepcion"]),
    "retiro guiado": ("lacteos:guia_retiro", ["retiro", "recall"]),
}


def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def _r(texto, navegar=None, datos=None):
    return {"respuesta": texto, "accion": {"navegar": navegar} if navegar else None, "datos": datos}


def _producto_en(texto):
    if "yogur" in texto:
        return m.Producto.objects.filter(tipo="yogur").first()
    if "queso" in texto:
        return m.Producto.objects.filter(tipo="queso").first()
    if "leche" in texto:
        return m.Producto.objects.filter(tipo="leche").first()
    return None


def responder(mensaje: str, usuario=None) -> dict:
    original = mensaje.strip()
    t = _norm(original)
    res = _intencion(original, t, usuario)
    registrar(getattr(usuario, "username", "anónimo"), "usuario", "chatbot", "", {"pregunta": original[:200],
              "respuesta": res["respuesta"][:200]})
    return res


def _intencion(original: str, t: str, usuario) -> dict:
    if not t:
        return _r("No escuché nada. Intenta de nuevo.")
    if re.search(r"\b(hola|buenos|buenas)\b", t):
        return _r("¡Hola! Soy el asistente de la planta de lácteos. Puedo rastrear lotes, decirte el stock, "
                  "los lotes en riesgo, las alertas, la temperatura de la cámara y proponer despachos. "
                  "Di «ayuda» para ver ejemplos.")
    if "ayuda" in t or "que puedes" in t:
        return _r("Ejemplos: «rastrea el lote LP1L-20261120-001», «stock de yogur», «lotes en riesgo», "
                  "«temperatura de la cámara», «alertas abiertas», «litros recibidos hoy», «merma», "
                  "«pedidos pendientes», «propón despacho del pedido PD-20261125-001», «abrir inventario».")

    lote_m = PATRON_LOTE.search(original)
    if lote_m:
        lote = m.Lote.objects.filter(codigo__iexact=lote_m.group(1)).first()
        if not lote:
            return _r(f"No encontré el lote {lote_m.group(1)}.")
        tr = servicios.trazabilidad(lote)
        proveedores = sorted({e["proveedor"] for e in tr["entregas"]})
        texto = (f"Lote {lote.codigo} de {lote.producto.nombre}, elaborado el "
                 f"{timezone.localtime(lote.fecha_elaboracion):%d/%m %H:%M}. Vida restante "
                 f"{lote.vida_restante_dias or 0:.1f} días; estado {lote.get_estado_display().lower()}; "
                 f"stock {lote.stock} unidades. Leche de {', '.join(proveedores) or 'origen no registrado'}"
                 f" ({len(tr['animales'])} animales identificados). Se despachó a "
                 f"{len({d['cliente'] for d in tr['despachos']})} cliente(s).")
        return _r(texto, reverse("lacteos:lote", args=[lote.codigo]), tr)

    pedido_m = PATRON_PEDIDO.search(original)
    if pedido_m and ("propon" in t or "despach" in t):
        pedido = m.Pedido.objects.filter(codigo__iexact=pedido_m.group(1)).first()
        if not pedido:
            return _r(f"No encontré el pedido {pedido_m.group(1)}.")
        try:
            p = agente.generar_propuesta(pedido)
        except ValueError as exc:
            return _r(str(exc))
        return _r(f"Generé la propuesta {p.codigo} con {len(p.lineas)} línea(s) y "
                  f"{len(p.acciones_bloqueadas)} acción(es) bloqueada(s). Debe aprobarla un responsable.",
                  reverse("lacteos:propuesta", args=[p.codigo]))

    for nombre, (ruta, claves) in PAGINAS.items():
        if re.search(r"\b(abre|abrir|ir a|ve a|llevame|navega)\b", t) and any(c in t for c in claves):
            return _r(f"Abriendo {nombre}.", reverse(ruta))

    if "riesgo" in t or "por vencer" in t or "vencer" in t:
        lotes = [l for l in servicios.lotes_con_stock() if l.vida_restante_dias is not None
                 and l.vida_restante_dias < max(3, l.producto.vida_min_despacho_dias)]
        if not lotes:
            return _r("No hay lotes en riesgo en este momento.")
        detalle = "; ".join(f"{l.codigo} ({l.vida_restante_dias:.1f} d, {l.stock_actual} u)" for l in lotes[:6])
        return _r(f"Hay {len(lotes)} lote(s) en riesgo: {detalle}.", reverse("lacteos:inventario"))

    if "stock" in t or "inventario" in t or "cuanto hay" in t or "existencia" in t:
        prod = _producto_en(t)
        qs = servicios.lotes_con_stock(prod)
        total = sum(l.stock_actual for l in qs)
        que = prod.nombre if prod else "todos los productos"
        return _r(f"Stock de {que}: {total} unidades en {qs.count()} lote(s).", reverse("lacteos:inventario"))

    if "temperatura" in t or "camara" in t or "tanque" in t or "frio" in t:
        partes = []
        for s in m.Sensor.objects.filter(activo=True):
            if s.ultima_temperatura is None:
                partes.append(f"{s.nombre}: sin datos")
            else:
                estado = "en rango" if s.temp_min <= s.ultima_temperatura <= s.temp_max else "FUERA DE RANGO"
                partes.append(f"{s.nombre}: {s.ultima_temperatura:.1f} °C ({estado})")
        return _r("; ".join(partes) or "No hay sensores registrados.", reverse("lacteos:sensores"))

    if "alerta" in t or "alarma" in t:
        abiertas = m.Alerta.objects.filter(atendida=False)
        n = abiertas.count()
        if not n:
            return _r("No hay alertas abiertas.")
        ult = "; ".join(a.mensaje for a in abiertas[:3])
        return _r(f"Hay {n} alerta(s) abierta(s). Las más recientes: {ult}.", reverse("lacteos:alertas"))

    if "litros" in t or "leche recibida" in t:
        hoy = timezone.localdate()
        ent = m.EntregaLeche.objects.filter(fecha_hora_llegada__date=hoy)
        litros = sum(e.litros for e in ent)
        return _r(f"Hoy se han recibido {litros:.0f} litros en {ent.count()} entrega(s).", reverse("lacteos:entregas"))

    if "pedido" in t and ("pendiente" in t or "cuantos" in t):
        pend = m.Pedido.objects.filter(estado="pendiente")
        return _r(f"Hay {pend.count()} pedido(s) pendiente(s)" +
                  (f": {', '.join(p.codigo + ' de ' + p.cliente.nombre for p in pend[:5])}." if pend else "."),
                  reverse("lacteos:pedidos"))

    for clave, (grupo, kpi, nombre, unidad) in {
        "merma": ("almacenamiento", "merma_pct", "La merma por vencimiento", "%"),
        "rechazo": ("recepcion", "rechazo_pct", "El rechazo de leche en recepción", "%"),
        "exactitud": ("almacenamiento", "exactitud_inventario_pct", "La exactitud de inventario", "%"),
        "a tiempo": ("transporte", "entregas_a_tiempo_pct", "Las entregas a tiempo", "%"),
        "perfecto": ("distribucion", "pedido_perfecto_pct", "El pedido perfecto", "%"),
        "co2": ("transporte", "co2_kg", "Las emisiones de transporte", "kg CO₂"),
    }.items():
        if clave in t:
            v = servicios.kpis(30)[grupo][kpi]
            return _r(f"{nombre} de los últimos 30 días es {v if v is not None else 'sin datos'} {unidad}.",
                      reverse("lacteos:analitica"))

    if settings.ANTHROPIC_API_KEY:
        try:
            return _r(_llm(original))
        except Exception:
            pass
    return _r("No entendí la consulta. Di «ayuda» para ver lo que puedo hacer.")


def _llm(pregunta: str) -> str:
    contexto = servicios.kpis(30)
    cuerpo = {
        "model": settings.ANTHROPIC_MODEL, "max_tokens": 400,
        "system": ("Eres el asistente de la planta de lácteos de la UPEC (Tulcán). Responde en español, breve, "
                   "usando solo los datos del contexto. Si no están, dilo. No inventes cifras."),
        "messages": [{"role": "user", "content": f"Contexto KPI: {json.dumps(contexto, ensure_ascii=False, default=str)}"
                                                 f"\n\nPregunta: {pregunta}"}],
    }
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(cuerpo).encode(),
                                 headers={"x-api-key": settings.ANTHROPIC_API_KEY,
                                          "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        datos = json.loads(r.read().decode())
    return "".join(b.get("text", "") for b in datos.get("content", [])).strip()
