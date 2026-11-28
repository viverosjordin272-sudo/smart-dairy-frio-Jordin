"""
Fase F8: entrena el modelo de vida útil restante con los ensayos registrados.

    python manage.py entrenar_vida_util

Divide los ensayos en entrenamiento (75 %) y prueba (25 %), compara el error
(MAE, días) del modelo Ridge frente al modelo cinético y guarda los
coeficientes en modelos/vida_util.json (el servidor los aplica sin scikit-learn).
"""
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from lacteos import models as m
from lacteos.nucleo import vida_util


class Command(BaseCommand):
    help = "Entrena el modelo de vida útil restante (Ridge) con los ensayos"

    def add_arguments(self, parser):
        parser.add_argument("--minimo", type=int, default=15, help="Ensayos mínimos para entrenar")

    def handle(self, *args, **o):
        try:
            import numpy as np
            from sklearn.linear_model import Ridge
            from sklearn.model_selection import train_test_split
        except ImportError as exc:
            raise CommandError("Instale numpy y scikit-learn: pip install -r requirements.txt") from exc
        ensayos = [e for e in m.EnsayoVidaUtil.objects.select_related("lote__producto") if e.fin_falla and e.caracteristicas]
        if len(ensayos) < o["minimo"]:
            raise CommandError(f"Solo hay {len(ensayos)} ensayos terminados (mínimo {o['minimo']})")
        X = np.array([vida_util.vector_caracteristicas(e.caracteristicas) for e in ensayos])
        y = np.array([e.vida_restante_real_dias for e in ensayos])
        cin = np.array([e.lote.producto.vida_util_ref_dias * (1 - e.caracteristicas["fraccion_cinetica"]) for e in ensayos])
        Xtr, Xte, ytr, yte, _, cte = train_test_split(X, y, cin, test_size=0.25, random_state=42)
        modelo = Ridge(alpha=1.0).fit(Xtr, ytr)
        pred = np.clip(modelo.predict(Xte), 0, None)
        mae_ml = float(np.mean(np.abs(pred - yte)))
        mae_cin = float(np.mean(np.abs(cte - yte)))
        salida = {
            "caracteristicas": vida_util.CARACTERISTICAS,
            "coeficientes": [float(c) for c in modelo.coef_],
            "intercepto": float(modelo.intercept_),
            "metricas": {"n_entrenamiento": len(ytr), "n_prueba": len(yte), "mae_ml_dias": round(mae_ml, 3),
                         "mae_cinetico_dias": round(mae_cin, 3), "r2_prueba": round(float(modelo.score(Xte, yte)), 3)},
        }
        ruta = settings.MODELO_VIDA_UTIL
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(salida, indent=2), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(
            f"Modelo guardado en {ruta}. MAE prueba: ML {mae_ml:.2f} d vs cinético {mae_cin:.2f} d "
            f"(n={len(y)})"))
        if mae_ml >= mae_cin:
            self.stdout.write(self.style.WARNING("El modelo ML no mejora al cinético: considere USAR_MODELO_ML=0"))
