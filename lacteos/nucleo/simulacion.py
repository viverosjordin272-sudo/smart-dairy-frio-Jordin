"""
Simulación del experimento E2: FIFO vs FEFO por fecha vs FEFO dinámico.

Se reproduce día a día la operación con los lotes reales (cantidad, fecha de
elaboración, vida útil nominal y vida útil estimada a partir de su historia
térmica) y la demanda real de los pedidos. Así se comparan las tres políticas
sobre exactamente los mismos datos ("simulación con datos reales", tabla 1.4).

Supuestos (documentarlos en el informe):
* La vida "real" de cada lote es la estimada con su historia térmica
  (modelo cinético o modelo ML calibrado).
* FIFO y FEFO por fecha solo conocen la fecha impresa: despachan lotes que en
  realidad ya no cumplen la vida que exige el cliente; esas unidades se cuentan
  como devoluciones/reclamos.
* El FEFO dinámico conoce la vida estimada, con un error opcional (MAE del
  modelo) para no sobreestimar su beneficio.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .fefo import FEFO, FEFO_DINAMICO, FIFO, LoteDisponible, asignar


@dataclass
class LoteSim:
    codigo: str
    producto: str
    dia_elaboracion: int          # día 0, 1, 2, ...
    cantidad: int
    vida_nominal_dias: float      # la que se imprime en la etiqueta
    vida_real_dias: float         # vida total estimada con la historia térmica


@dataclass
class PedidoSim:
    dia: int
    producto: str
    cantidad: int
    vida_min_cliente: float


@dataclass
class ResultadoSim:
    politica: str
    producidas: int = 0
    demandadas: int = 0
    entregadas: int = 0
    merma_vencidas_planta: int = 0
    devoluciones: int = 0
    vida_restante_al_cliente: list[float] = field(default_factory=list)

    @property
    def merma_total(self) -> int:
        return self.merma_vencidas_planta + self.devoluciones

    @property
    def merma_pct(self) -> float:
        return 100.0 * self.merma_total / self.producidas if self.producidas else 0.0

    @property
    def nivel_servicio_pct(self) -> float:
        aceptadas = self.entregadas - self.devoluciones
        return 100.0 * aceptadas / self.demandadas if self.demandadas else 0.0

    @property
    def vida_media_cliente(self) -> float:
        v = self.vida_restante_al_cliente
        return sum(v) / len(v) if v else 0.0

    def como_dict(self) -> dict:
        return {
            "politica": self.politica,
            "producidas": self.producidas,
            "demandadas": self.demandadas,
            "entregadas": self.entregadas,
            "vencidas_en_planta": self.merma_vencidas_planta,
            "devoluciones": self.devoluciones,
            "merma_total": self.merma_total,
            "merma_pct": round(self.merma_pct, 2),
            "nivel_servicio_pct": round(self.nivel_servicio_pct, 2),
            "vida_media_al_cliente_dias": round(self.vida_media_cliente, 2),
        }


def simular(lotes: list[LoteSim], pedidos: list[PedidoSim], politica: str,
            error_estimacion_dias: float = 0.0, semilla: int = 7) -> ResultadoSim:
    rng = random.Random(semilla)
    res = ResultadoSim(politica)
    stock = {l.codigo: 0 for l in lotes}
    por_codigo = {l.codigo: l for l in lotes}
    sesgo = {l.codigo: rng.gauss(0, error_estimacion_dias) if error_estimacion_dias else 0.0 for l in lotes}
    if not lotes:
        return res
    ultimo_dia = max([l.dia_elaboracion for l in lotes] + [p.dia for p in pedidos])
    for dia in range(0, ultimo_dia + 1):
        # 1) Entra la producción del día
        for l in lotes:
            if l.dia_elaboracion == dia:
                stock[l.codigo] += l.cantidad
                res.producidas += l.cantidad
        # 2) Se atienden los pedidos del día
        for p in [p for p in pedidos if p.dia == dia]:
            res.demandadas += p.cantidad
            disponibles = []
            for cod, s in stock.items():
                l = por_codigo[cod]
                if s <= 0 or l.producto != p.producto:
                    continue
                edad = dia - l.dia_elaboracion
                if politica == FEFO_DINAMICO:
                    vida_conocida = l.vida_real_dias + sesgo[cod] - edad
                else:
                    vida_conocida = l.vida_nominal_dias - edad
                disponibles.append(LoteDisponible(
                    codigo=cod, producto=l.producto,
                    fecha_elaboracion=l.dia_elaboracion,  # type: ignore[arg-type]
                    vencimiento_nominal=l.dia_elaboracion + l.vida_nominal_dias,  # type: ignore[arg-type]
                    vida_restante_dias=vida_conocida, stock=s))
            r = asignar(disponibles, p.cantidad, politica, p.vida_min_cliente)
            for a in r.asignaciones:
                l = por_codigo[a.lote]
                stock[a.lote] -= a.cantidad
                res.entregadas += a.cantidad
                vida_real_restante = l.vida_real_dias - (dia - l.dia_elaboracion)
                res.vida_restante_al_cliente.extend([vida_real_restante] * a.cantidad)
                if vida_real_restante < p.vida_min_cliente:
                    res.devoluciones += a.cantidad
        # 3) Al cierre se descarta lo que realmente venció en cámara
        for cod, s in stock.items():
            l = por_codigo[cod]
            if s > 0 and l.vida_real_dias - (dia + 1 - l.dia_elaboracion) <= 0:
                res.merma_vencidas_planta += s
                stock[cod] = 0
    return res


def comparar(lotes: list[LoteSim], pedidos: list[PedidoSim], error_estimacion_dias: float = 0.0) -> list[dict]:
    return [simular(lotes, pedidos, p, error_estimacion_dias).como_dict() for p in (FIFO, FEFO, FEFO_DINAMICO)]
