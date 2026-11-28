"""Pruebas estadísticas sencillas para la comparación antes/después."""
from __future__ import annotations

import math
from statistics import mean, stdev


def welch(a: list[float], b: list[float]) -> dict:
    """Prueba t de Welch (varianzas distintas). Devuelve t, gl y p (si hay SciPy)."""
    if len(a) < 2 or len(b) < 2:
        return {"n_a": len(a), "n_b": len(b), "t": None, "gl": None, "p": None,
                "media_a": mean(a) if a else None, "media_b": mean(b) if b else None}
    ma, mb = mean(a), mean(b)
    va, vb = stdev(a) ** 2, stdev(b) ** 2
    na, nb = len(a), len(b)
    se = math.sqrt(va / na + vb / nb)
    t = (ma - mb) / se if se > 0 else math.inf
    gl_num = (va / na + vb / nb) ** 2
    gl_den = (va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1)
    gl = gl_num / gl_den if gl_den > 0 else float(na + nb - 2)
    p = None
    try:
        from scipy import stats  # opcional
        p = float(2 * stats.t.sf(abs(t), gl))
    except Exception:
        pass
    return {"n_a": na, "n_b": nb, "media_a": ma, "media_b": mb, "de_a": math.sqrt(va),
            "de_b": math.sqrt(vb), "t": t, "gl": gl, "p": p,
            "variacion_pct": (mb - ma) / ma * 100 if ma else None}


def puntaje_sus(respuestas: list[int]) -> float:
    """Puntaje SUS (0–100) a partir de 10 respuestas en escala 1–5."""
    if len(respuestas) != 10 or any(r < 1 or r > 5 for r in respuestas):
        raise ValueError("SUS requiere 10 respuestas entre 1 y 5")
    total = 0
    for i, r in enumerate(respuestas):
        total += (r - 1) if i % 2 == 0 else (5 - r)
    return total * 2.5
