"""
Cuaderno de análisis (versión script) para el informe de resultados.

    python manage.py exportar_powerbi          # genera analitica/datos/*.csv
    python analitica/analisis_experimentos.py  # estadística descriptiva y pruebas

Produce: analitica/salidas/resumen.md y figuras PNG (si matplotlib está instalado).
"""
from pathlib import Path

import pandas as pd
from scipy import stats

DATOS = Path(__file__).parent / "datos"
SALIDA = Path(__file__).parent / "salidas"
SALIDA.mkdir(exist_ok=True)
leer = lambda t: pd.read_csv(DATOS / f"{t}.csv", encoding="utf-8-sig")  # noqa: E731
lineas = ["# Resultados del análisis de datos\n"]

# 1) Limpieza y calidad del dato -------------------------------------------------
lect = leer("lecturas")
lect["fecha_hora"] = pd.to_datetime(lect["fecha_hora"])
n0 = len(lect)
lect = lect.drop_duplicates(["sensor_codigo", "fecha_hora"])
imposibles = lect[(lect.temperatura < -30) | (lect.temperatura > 100)]
lect = lect.drop(imposibles.index)
lineas.append(f"## Calidad del dato\n- Lecturas: {n0}; duplicadas eliminadas: {n0 - len(lect) - len(imposibles)}; "
              f"valores imposibles: {len(imposibles)}\n")
for s, g in lect.groupby("sensor_codigo"):
    g = g.sort_values("fecha_hora")
    dias = (g.fecha_hora.max() - g.fecha_hora.min()).total_seconds() / 86400
    esperado = dias * 24 * 12  # a 5 min
    lineas.append(f"- {s}: {len(g)} lecturas · completitud ≈ {100 * len(g) / max(esperado, 1):.1f} % (base 5 min) · "
                  f"media {g.temperatura.mean():.2f} °C · fuera de rango {100 * g.fuera_rango.mean():.1f} %")

# 2) Descriptiva de volumen y merma ------------------------------------------------
ent = leer("entregas")
lineas.append(f"\n## Abastecimiento\n- Litros recibidos: {ent.litros.sum():.0f}; % rechazo: "
              f"{100 * (ent.estado == 'rechazada').mean():.1f} %")
mov = leer("movimientos")
mov["fecha"] = pd.to_datetime(mov["fecha"])
lotes = leer("lotes")
lotes["fecha_elaboracion"] = pd.to_datetime(lotes["fecha_elaboracion"])

# 3) Antes / después (cambie la fecha de corte por la de implementación real) --------
CORTE = lotes.fecha_elaboracion.min() + (lotes.fecha_elaboracion.max() - lotes.fecha_elaboracion.min()) / 2
merma_dia = (mov[mov.tipo == "merma"].assign(dia=lambda d: d.fecha.dt.date).groupby("dia").cantidad.sum().abs())
prod_dia = lotes.assign(dia=lambda d: d.fecha_elaboracion.dt.date).groupby("dia").cantidad_producida.sum()
tasa = (merma_dia.reindex(prod_dia.index, fill_value=0) / prod_dia * 100).rename("merma_pct").reset_index()
tasa["periodo"] = ["antes" if pd.Timestamp(d) < CORTE else "despues" for d in tasa.dia]
a, b = tasa[tasa.periodo == "antes"].merma_pct, tasa[tasa.periodo == "despues"].merma_pct
u = stats.mannwhitneyu(a, b, alternative="greater") if len(a) > 2 and len(b) > 2 else None
lineas.append(f"\n## Merma diaria (%) antes vs después (corte {CORTE:%Y-%m-%d})\n- Antes: media {a.mean():.2f} % (n={len(a)})"
              f"\n- Después: media {b.mean():.2f} % (n={len(b)})\n- Mann-Whitney U (antes > después): "
              f"{'p = %.4f' % u.pvalue if u else 'datos insuficientes'}")

# 4) E1: simulacros de rastreo ----------------------------------------------------
sim = leer("simulacros")
if len(sim):
    pa, ap = sim[sim.metodo == "papel"].minutos, sim[sim.metodo == "aplicativo"].minutos
    t = stats.ttest_ind(pa, ap, equal_var=False) if len(pa) > 1 and len(ap) > 1 else None
    lineas.append(f"\n## E1 · Tiempo de rastreo\n- Papel: {pa.mean():.1f} min (n={len(pa)}) · Aplicativo: {ap.mean():.1f} min "
                  f"(n={len(ap)})\n- Welch: {'t = %.2f, p = %.4f' % (t.statistic, t.pvalue) if t else 'datos insuficientes'}")
else:
    lineas.append("\n## E1\n- Sin simulacros registrados todavía.")

# 5) SUS --------------------------------------------------------------------------
sus = leer("sus")
if len(sus):
    lineas.append(f"\n## Usabilidad (SUS)\n- n = {len(sus)} · media {sus.puntaje.mean():.1f} · DE {sus.puntaje.std():.1f} "
                  f"· mín {sus.puntaje.min():.1f} · máx {sus.puntaje.max():.1f}")

(SALIDA / "resumen.md").write_text("\n".join(lineas), encoding="utf-8")
print("\n".join(lineas))

try:
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 3))
    for s, g in lect.groupby("sensor_codigo"):
        ax.plot(g.fecha_hora, g.temperatura, lw=0.6, label=s)
    ax.axhline(6, color="red", ls="--", lw=0.8)
    ax.set_ylabel("°C")
    ax.legend()
    fig.tight_layout()
    fig.savefig(SALIDA / "temperaturas.png", dpi=150)
    fig, ax = plt.subplots(figsize=(5, 3))
    ax.boxplot([a, b], tick_labels=["Antes", "Después"])
    ax.set_ylabel("Merma diaria (%)")
    fig.tight_layout()
    fig.savefig(SALIDA / "merma_antes_despues.png", dpi=150)
    print(f"Figuras en {SALIDA}")
except ImportError:
    pass
