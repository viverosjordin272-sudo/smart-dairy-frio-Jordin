"""
Políticas de despacho: FIFO, FEFO por fecha y FEFO dinámico.

Python puro: lo usan el aplicativo, el agente y la simulación del experimento E2.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

FIFO = "fifo"
FEFO = "fefo"
FEFO_DINAMICO = "fefo_dinamico"
POLITICAS = {
    FIFO: "FIFO (orden de elaboración)",
    FEFO: "FEFO por fecha de vencimiento impresa",
    FEFO_DINAMICO: "FEFO dinámico (vida restante estimada)",
}


@dataclass
class LoteDisponible:
    codigo: str
    producto: str
    fecha_elaboracion: datetime | date
    vencimiento_nominal: datetime | date
    vida_restante_dias: float
    stock: int
    estado: str = "liberado"


@dataclass
class Asignacion:
    lote: str
    cantidad: int
    vida_restante_dias: float


@dataclass
class ResultadoAsignacion:
    asignaciones: list[Asignacion] = field(default_factory=list)
    faltante: int = 0
    descartados: list[dict] = field(default_factory=list)  # lotes no aptos y motivo


def ordenar(lotes: list[LoteDisponible], politica: str) -> list[LoteDisponible]:
    if politica == FIFO:
        return sorted(lotes, key=lambda l: (l.fecha_elaboracion, l.codigo))
    if politica == FEFO:
        return sorted(lotes, key=lambda l: (l.vencimiento_nominal, l.codigo))
    if politica == FEFO_DINAMICO:
        return sorted(lotes, key=lambda l: (l.vida_restante_dias, l.codigo))
    raise ValueError(f"Política desconocida: {politica}")


def asignar(
    lotes: list[LoteDisponible],
    cantidad: int,
    politica: str = FEFO_DINAMICO,
    vida_min_cliente: float = 0.0,
) -> ResultadoAsignacion:
    """
    Asigna ``cantidad`` unidades a partir de los lotes según la política.

    En FEFO dinámico se excluyen los lotes cuya vida restante estimada es menor
    que la que exige el cliente (esos lotes deben ir a un canal de venta rápida
    o a retiro, y generan alerta). FIFO y FEFO por fecha, como en la práctica
    actual, no conocen la vida real y no pueden excluirlos.
    """
    res = ResultadoAsignacion()
    candidatos = []
    for l in lotes:
        if l.stock <= 0:
            continue
        if l.estado != "liberado":
            res.descartados.append({"lote": l.codigo, "motivo": f"estado {l.estado}"})
            continue
        if l.vida_restante_dias <= 0:
            res.descartados.append({"lote": l.codigo, "motivo": "vencido (vida restante 0)"})
            continue
        if politica == FEFO_DINAMICO and l.vida_restante_dias < vida_min_cliente:
            res.descartados.append({
                "lote": l.codigo,
                "motivo": f"vida restante {l.vida_restante_dias:.1f} d < {vida_min_cliente:.1f} d exigidos",
            })
            continue
        candidatos.append(l)
    pendiente = cantidad
    for l in ordenar(candidatos, politica):
        if pendiente <= 0:
            break
        toma = min(l.stock, pendiente)
        res.asignaciones.append(Asignacion(l.codigo, toma, l.vida_restante_dias))
        pendiente -= toma
    res.faltante = max(0, pendiente)
    return res
