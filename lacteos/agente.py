"""
Agente de despacho con gobernanza (fase F9).

Principios:
  1. Mínimo privilegio: el agente solo dispone de herramientas de LECTURA
     (inventario FEFO, pedidos pendientes) y de una única herramienta de
     ESCRITURA acotada: crear una propuesta en estado «pendiente».
  2. Aprobación humana: solo un usuario con el permiso
     ``lacteos.change_propuestaagente`` puede aprobar; al aprobar se crea el
     despacho (servicios.ejecutar_despacho).
  3. Validación: toda propuesta (de reglas o del LLM) pasa por ``validar``;
     las líneas que violan las reglas se bloquean y se cuentan (E3).
  4. Auditoría: cada herramienta y cada decisión quedan en RegistroAuditoria.

Si ANTHROPIC_API_KEY está configurada, el LLM elige los lotes y redacta la
justificación; si no, se usa el planificador por reglas (FEFO dinámico).
"""
from __future__ import annotations

import json
import time
import urllib.request

from django.conf import settings
from django.utils import timezone

from core.auditoria import registrar

from . import models as m
from . import servicios
from .nucleo import fefo

ACTOR = "agente-despacho"


# --------------------------------------------------------------------------
# Herramientas del agente (las mismas que expone el servidor MCP por la API)
# --------------------------------------------------------------------------
def herramienta_inventario_fefo(codigo_producto: str) -> list[dict]:
    p = m.Producto.objects.get(codigo=codigo_producto)
    datos = [{"lote": d.codigo, "stock": d.stock, "vida_restante_dias": round(d.vida_restante_dias, 2),
              "vencimiento_nominal": str(d.vencimiento_nominal), "estado": d.estado}
             for d in servicios.ranking(p, fefo.FEFO_DINAMICO)]
    registrar(ACTOR, "agente", "herramienta:inventario_fefo", codigo_producto, {"n": len(datos)})
    return datos


def herramienta_pedidos_pendientes() -> list[dict]:
    datos = []
    for p in m.Pedido.objects.filter(estado=m.Pedido.Estado.PENDIENTE).select_related("cliente"):
        datos.append({"pedido": p.codigo, "cliente": p.cliente.nombre, "tipo_cliente": p.cliente.tipo,
                      "vida_min_requerida_dias": p.cliente.vida_min_requerida_dias,
                      "fecha_requerida": p.fecha_requerida.isoformat() if p.fecha_requerida else None,
                      "lineas": [{"producto": ln.producto.codigo, "cantidad": ln.cantidad} for ln in p.lineas.all()]})
    registrar(ACTOR, "agente", "herramienta:pedidos_pendientes", "", {"n": len(datos)})
    return datos


# --------------------------------------------------------------------------
# Validación (guardas que bloquean acciones riesgosas)
# --------------------------------------------------------------------------
def validar(pedido: m.Pedido, lineas: list[dict]) -> tuple[list[dict], list[dict]]:
    validas, bloqueadas = [], []
    pedidas = {ln.producto.codigo: ln.cantidad for ln in pedido.lineas.select_related("producto")}
    asignado: dict[str, int] = {}
    reservado: dict[str, int] = {}
    for ln in lineas:
        motivo = None
        lote = m.Lote.objects.filter(codigo=ln.get("lote")).select_related("producto").first()
        cant = int(ln.get("cantidad") or 0)
        if not lote:
            motivo = "lote inexistente"
        elif lote.producto.codigo not in pedidas:
            motivo = "producto no solicitado en el pedido"
        elif lote.estado != m.Lote.Estado.LIBERADO:
            motivo = f"lote en estado {lote.estado}"
        elif cant <= 0:
            motivo = "cantidad no válida"
        elif lote.stock - reservado.get(lote.codigo, 0) < cant:
            motivo = f"stock insuficiente ({lote.stock})"
        elif (lote.vida_restante_dias or 0) <= 0:
            motivo = "lote vencido según vida útil dinámica"
        elif (lote.vida_restante_dias or 0) < pedido.cliente.vida_min_requerida_dias:
            motivo = (f"vida restante {lote.vida_restante_dias:.1f} d menor a la exigida por el cliente "
                      f"({pedido.cliente.vida_min_requerida_dias} d)")
        elif asignado.get(lote.producto.codigo, 0) + cant > pedidas[lote.producto.codigo]:
            motivo = "cantidad mayor a la solicitada"
        if motivo:
            bloqueadas.append({**ln, "motivo": motivo})
            continue
        asignado[lote.producto.codigo] = asignado.get(lote.producto.codigo, 0) + cant
        reservado[lote.codigo] = reservado.get(lote.codigo, 0) + cant
        validas.append({"producto": lote.producto.codigo, "lote": lote.codigo, "cantidad": cant,
                        "vida_restante_dias": lote.vida_restante_dias})
    return validas, bloqueadas


# --------------------------------------------------------------------------
# Planificadores
# --------------------------------------------------------------------------
def _plan_reglas(pedido: m.Pedido) -> tuple[list[dict], list[dict], str]:
    lineas, faltantes, partes = [], [], []
    vida_min = pedido.cliente.vida_min_requerida_dias
    for pl in pedido.lineas.select_related("producto"):
        r = fefo.asignar(servicios.disponibles_para(pl.producto), pl.cantidad, fefo.FEFO_DINAMICO,
                         max(vida_min, pl.producto.vida_min_despacho_dias))
        for a in r.asignaciones:
            lineas.append({"producto": pl.producto.codigo, "lote": a.lote, "cantidad": a.cantidad,
                           "vida_restante_dias": round(a.vida_restante_dias, 2)})
        if r.faltante:
            faltantes.append({"producto": pl.producto.codigo, "cantidad": r.faltante})
        partes.append(f"{pl.producto.nombre}: {', '.join(f'{a.lote} ({a.cantidad} u, {a.vida_restante_dias:.1f} d)' for a in r.asignaciones) or 'sin lotes aptos'}"
                      + (f"; excluidos {len(r.descartados)} lote(s) por vida o estado" if r.descartados else ""))
    texto = (f"FEFO dinámico: se despachan primero los lotes con menor vida restante que aún cumplen los "
             f"{vida_min} d que exige {pedido.cliente.nombre}. " + " | ".join(partes))
    return lineas, faltantes, texto


def _plan_llm(pedido: m.Pedido) -> tuple[list[dict], list[dict], str]:
    contexto = {
        "pedido": pedido.codigo, "cliente": pedido.cliente.nombre,
        "vida_min_requerida_dias": pedido.cliente.vida_min_requerida_dias,
        "lineas": [{"producto": ln.producto.codigo, "cantidad": ln.cantidad,
                    "lotes_disponibles": herramienta_inventario_fefo(ln.producto.codigo)}
                   for ln in pedido.lineas.select_related("producto")],
    }
    instruccion = (
        "Eres el agente de despacho de la planta de lácteos de la UPEC. Asigna lotes al pedido aplicando "
        "FEFO dinámico: primero el lote con menor vida restante que cumpla la vida mínima del cliente; nunca "
        "uses lotes no liberados ni con vida menor a la exigida; no superes el stock ni la cantidad pedida. "
        "Responde SOLO un JSON con las claves: lineas (lista de {producto, lote, cantidad}), faltantes "
        "(lista de {producto, cantidad}) y justificacion (texto breve en español)."
    )
    cuerpo = {
        "model": settings.ANTHROPIC_MODEL, "max_tokens": 1200,
        "system": instruccion,
        "messages": [{"role": "user", "content": json.dumps(contexto, ensure_ascii=False)}],
    }
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=json.dumps(cuerpo).encode(),
                                 headers={"x-api-key": settings.ANTHROPIC_API_KEY,
                                          "anthropic-version": "2023-06-01", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        respuesta = json.loads(r.read().decode())
    texto = "".join(b.get("text", "") for b in respuesta.get("content", []))
    ini, fin = texto.find("{"), texto.rfind("}")
    datos = json.loads(texto[ini:fin + 1])
    return datos.get("lineas", []), datos.get("faltantes", []), datos.get("justificacion", "")


def generar_propuesta(pedido: m.Pedido, usar_llm: bool | None = None, fecha=None) -> m.PropuestaAgente:
    """Herramienta de escritura del agente: crea una propuesta PENDIENTE."""
    if pedido.estado not in (m.Pedido.Estado.PENDIENTE, m.Pedido.Estado.PROPUESTO):
        raise ValueError(f"El pedido {pedido.codigo} está {pedido.get_estado_display()}")
    usar_llm = bool(settings.ANTHROPIC_API_KEY) if usar_llm is None else usar_llm
    t0 = time.perf_counter()
    origen = "reglas"
    if usar_llm:
        try:
            lineas, faltantes, justificacion = _plan_llm(pedido)
            origen = "llm"
        except Exception as exc:  # el LLM no está disponible: se recurre a las reglas
            registrar(ACTOR, "agente", "llm_no_disponible", pedido.codigo, {"error": str(exc)}, "error")
            lineas, faltantes, justificacion = _plan_reglas(pedido)
    else:
        lineas, faltantes, justificacion = _plan_reglas(pedido)
    validas, bloqueadas = validar(pedido, lineas)
    prop = m.PropuestaAgente.objects.create(
        pedido=pedido, lineas=validas, faltantes=faltantes, acciones_bloqueadas=bloqueadas,
        justificacion=justificacion, generado_por=origen, tiempo_generacion_s=round(time.perf_counter() - t0, 3),
        fecha=fecha or timezone.now())
    pedido.estado = m.Pedido.Estado.PROPUESTO
    pedido.save(update_fields=["estado"])
    registrar(ACTOR, "agente", "proponer_despacho", prop.codigo,
              {"pedido": pedido.codigo, "lineas": validas, "bloqueadas": bloqueadas, "origen": origen},
              "bloqueado" if bloqueadas else "ok")
    return prop


def aprobar(propuesta: m.PropuestaAgente, usuario, vehiculo=None, correcta: bool | None = True,
            comentario: str = "", km: float | None = None, fecha=None) -> m.Despacho:
    """Solo personas: ejecuta la propuesta creando el despacho."""
    if not usuario or not usuario.has_perm("lacteos.change_propuestaagente"):
        registrar(getattr(usuario, "username", "anónimo"), "usuario", "aprobar_propuesta", propuesta.codigo,
                  {}, "bloqueado")
        raise PermissionError("El usuario no tiene permiso para aprobar despachos")
    if propuesta.estado != m.PropuestaAgente.Estado.PENDIENTE:
        raise ValueError("La propuesta ya fue revisada")
    # Revalida: el inventario pudo cambiar desde que se generó la propuesta
    validas, bloqueadas = validar(propuesta.pedido, propuesta.lineas)
    if bloqueadas:
        propuesta.acciones_bloqueadas = list(propuesta.acciones_bloqueadas) + bloqueadas
    d = servicios.ejecutar_despacho(
        propuesta.pedido.cliente, validas, usuario=usuario, pedido=propuesta.pedido, vehiculo=vehiculo,
        politica="fefo_dinamico", origen="agente", propuesta=propuesta, km=km, fecha=fecha,
        tiempo_planificacion_min=round((propuesta.tiempo_generacion_s or 0) / 60, 3))
    propuesta.estado = m.PropuestaAgente.Estado.APROBADA
    propuesta.revisado_por, propuesta.fecha_revision = usuario, fecha or timezone.now()
    propuesta.correcta, propuesta.comentario_revisor = correcta, comentario
    propuesta.save()
    registrar(usuario.username, "usuario", "aprobar_propuesta", propuesta.codigo, {"despacho": d.codigo})
    return d


def rechazar(propuesta: m.PropuestaAgente, usuario, comentario: str = "") -> None:
    propuesta.estado = m.PropuestaAgente.Estado.RECHAZADA
    propuesta.revisado_por, propuesta.fecha_revision = usuario, timezone.now()
    propuesta.correcta, propuesta.comentario_revisor = False, comentario
    propuesta.save()
    propuesta.pedido.estado = m.Pedido.Estado.PENDIENTE
    propuesta.pedido.save(update_fields=["estado"])
    registrar(usuario.username, "usuario", "rechazar_propuesta", propuesta.codigo, {"comentario": comentario})
