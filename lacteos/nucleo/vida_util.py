"""
Vida útil dinámica (eje de innovación del Proyecto 1).

Módulo de Python puro (no depende de Django) para poder probarlo y usarlo en
cuadernos de análisis.

Modelo cinético Q10
-------------------
La velocidad de deterioro relativa a la temperatura de referencia T_ref es:

    r(T) = Q10 ** ((T - T_ref) / 10)

Si un producto dura VU_ref días a T_ref, la fracción de vida consumida tras una
historia térmica {(t_i, T_i)} es:

    F = sum( w_etapa * r(T_i) * Δt_i ) / (VU_ref * 24 h)

y la vida restante, suponiendo que el lote sigue a T_ref, es:

    VR = max(0, (1 - F) * VU_ref)   [días]

Q10 y el peso de la etapa de acopio (leche cruda) son supuestos iniciales que
el grupo debe calibrar en la fase F8 con ensayos de vida útil reales.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Sequence

# Huecos mayores a este valor entre lecturas se consideran "sin datos".
HUECO_MAXIMO = timedelta(minutes=30)


def tasa_relativa(temperatura: float, t_ref: float = 4.0, q10: float = 2.5) -> float:
    """Velocidad de deterioro relativa a la temperatura de referencia."""
    return q10 ** ((temperatura - t_ref) / 10.0)


@dataclass
class ResumenTermico:
    """Resultado de integrar una historia térmica."""
    horas_equivalentes: float = 0.0      # horas a T_ref equivalentes
    horas_registradas: float = 0.0       # horas cubiertas por lecturas
    horas_sin_datos: float = 0.0         # huecos de sensor
    horas_fuera_rango: float = 0.0       # tiempo sobre temp_max
    grados_hora_sobre_ref: float = 0.0   # ∑ max(0, T - T_ref)·Δt
    temp_max: float | None = None
    temp_min: float | None = None
    suma_temp_horas: float = 0.0
    excursiones: int = 0                 # número de salidas de rango

    @property
    def temp_media(self) -> float | None:
        if self.horas_registradas <= 0:
            return None
        return self.suma_temp_horas / self.horas_registradas

    def sumar(self, otro: "ResumenTermico", peso: float = 1.0) -> None:
        self.horas_equivalentes += peso * otro.horas_equivalentes
        self.horas_registradas += otro.horas_registradas
        self.horas_sin_datos += otro.horas_sin_datos
        self.horas_fuera_rango += otro.horas_fuera_rango
        self.grados_hora_sobre_ref += otro.grados_hora_sobre_ref
        self.suma_temp_horas += otro.suma_temp_horas
        self.excursiones += otro.excursiones
        for attr, fn in (("temp_max", max), ("temp_min", min)):
            a, b = getattr(self, attr), getattr(otro, attr)
            if b is not None:
                setattr(self, attr, b if a is None else fn(a, b))


def integrar_historia(
    lecturas: Sequence[tuple[datetime, float]],
    inicio: datetime,
    fin: datetime,
    t_ref: float = 4.0,
    q10: float = 2.5,
    temp_max: float = 6.0,
    temp_sin_datos: float | None = None,
) -> ResumenTermico:
    """
    Integra las lecturas (ordenadas por tiempo) en el intervalo [inicio, fin].

    Cada lectura representa la temperatura desde su instante hasta la lectura
    siguiente (retención de orden cero), con un máximo de HUECO_MAXIMO. El
    tiempo no cubierto se integra a ``temp_sin_datos`` (por defecto T_ref) y se
    reporta en ``horas_sin_datos``.
    """
    r = ResumenTermico()
    if fin <= inicio:
        return r
    t_hueco = t_ref if temp_sin_datos is None else temp_sin_datos
    puntos = [(t, v) for t, v in lecturas if t < fin]
    # Lectura vigente al inicio (la última anterior a "inicio", si es reciente)
    previas = [p for p in puntos if p[0] <= inicio]
    posteriores = [p for p in puntos if p[0] > inicio]
    serie: list[tuple[datetime, float]] = []
    if previas and inicio - previas[-1][0] <= HUECO_MAXIMO:
        serie.append((inicio, previas[-1][1]))
    serie.extend(posteriores)

    cursor = inicio
    dentro = False
    for i, (t, temp) in enumerate(serie):
        if t > cursor:  # hueco antes de esta lectura
            h = (t - cursor).total_seconds() / 3600
            r.horas_sin_datos += h
            r.horas_equivalentes += tasa_relativa(t_hueco, t_ref, q10) * h
            cursor = t
        siguiente = serie[i + 1][0] if i + 1 < len(serie) else fin
        hasta = min(siguiente, fin, t + HUECO_MAXIMO)
        h = max(0.0, (hasta - t).total_seconds() / 3600)
        r.horas_registradas += h
        r.horas_equivalentes += tasa_relativa(temp, t_ref, q10) * h
        r.suma_temp_horas += temp * h
        r.grados_hora_sobre_ref += max(0.0, temp - t_ref) * h
        if temp > temp_max:
            r.horas_fuera_rango += h
            if not dentro:
                r.excursiones += 1
            dentro = True
        else:
            dentro = False
        r.temp_max = temp if r.temp_max is None else max(r.temp_max, temp)
        r.temp_min = temp if r.temp_min is None else min(r.temp_min, temp)
        cursor = hasta
    if cursor < fin:
        h = (fin - cursor).total_seconds() / 3600
        r.horas_sin_datos += h
        r.horas_equivalentes += tasa_relativa(t_hueco, t_ref, q10) * h
    return r


def vida_restante_dias(horas_equivalentes: float, vida_ref_dias: float) -> float:
    """Días de vida restantes a T_ref (no negativos)."""
    fraccion = horas_equivalentes / (vida_ref_dias * 24.0)
    return max(0.0, (1.0 - fraccion) * vida_ref_dias)


def fraccion_consumida(horas_equivalentes: float, vida_ref_dias: float) -> float:
    return min(1.0, horas_equivalentes / (vida_ref_dias * 24.0))


# ---------------------------------------------------------------------------
# Corrección con aprendizaje automático (fase F8)
# ---------------------------------------------------------------------------
CARACTERISTICAS = [
    "horas_desde_elaboracion",
    "fraccion_cinetica",
    "horas_fuera_rango",
    "grados_hora_sobre_ref",
    "temp_max",
    "temp_media",
    "horas_acopio_sobre_6",
    "producto_leche",
    "producto_yogur",
    "producto_queso",
]


def vector_caracteristicas(datos: dict) -> list[float]:
    return [float(datos.get(c) or 0.0) for c in CARACTERISTICAS]


@dataclass
class ModeloLineal:
    """Modelo de regresión lineal (Ridge) entrenado con scikit-learn y
    guardado como JSON para aplicarlo sin dependencias en el servidor."""
    caracteristicas: list[str]
    coeficientes: list[float]
    intercepto: float
    metricas: dict = field(default_factory=dict)

    @classmethod
    def cargar(cls, ruta: str | Path) -> "ModeloLineal | None":
        ruta = Path(ruta)
        if not ruta.exists():
            return None
        d = json.loads(ruta.read_text(encoding="utf-8"))
        return cls(d["caracteristicas"], d["coeficientes"], d["intercepto"], d.get("metricas", {}))

    def predecir(self, datos: dict) -> float:
        x = [float(datos.get(c) or 0.0) for c in self.caracteristicas]
        y = self.intercepto + sum(a * b for a, b in zip(self.coeficientes, x))
        return max(0.0, y)


def error_absoluto_medio(reales: Iterable[float], predichos: Iterable[float]) -> float:
    pares = list(zip(reales, predichos))
    if not pares:
        return math.nan
    return sum(abs(a - b) for a, b in pares) / len(pares)
