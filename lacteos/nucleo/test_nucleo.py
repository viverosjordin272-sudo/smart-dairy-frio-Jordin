"""Pruebas del núcleo (no requieren Django): python -m unittest lacteos.nucleo.test_nucleo"""
import unittest
from datetime import datetime, timedelta

from . import fefo, gs1, simulacion, vida_util
from .estadistica import puntaje_sus, welch


class PruebasVidaUtil(unittest.TestCase):
    def test_a_temperatura_de_referencia_consume_tiempo_real(self):
        t0 = datetime(2026, 11, 1)
        lect = [(t0 + timedelta(minutes=5 * i), 4.0) for i in range(12 * 24)]
        r = vida_util.integrar_historia(lect, t0, t0 + timedelta(days=1))
        self.assertAlmostEqual(r.horas_equivalentes, 24.0, places=3)
        self.assertAlmostEqual(vida_util.vida_restante_dias(r.horas_equivalentes, 10), 9.0, places=3)

    def test_excursion_acelera_deterioro(self):
        t0 = datetime(2026, 11, 1)
        lect = [(t0 + timedelta(minutes=5 * i), 14.0 if 24 <= i < 48 else 4.0) for i in range(288)]
        r = vida_util.integrar_historia(lect, t0, t0 + timedelta(days=1), q10=2.5, temp_max=6)
        self.assertGreater(r.horas_equivalentes, 24.0)
        self.assertEqual(r.excursiones, 1)
        self.assertAlmostEqual(r.horas_fuera_rango, 2.0, places=3)

    def test_huecos_sin_datos(self):
        t0 = datetime(2026, 11, 1)
        r = vida_util.integrar_historia([(t0, 4.0)], t0, t0 + timedelta(hours=2))
        self.assertAlmostEqual(r.horas_registradas, 0.5, places=3)
        self.assertAlmostEqual(r.horas_sin_datos, 1.5, places=3)


class PruebasFefo(unittest.TestCase):
    def setUp(self):
        d = datetime(2026, 11, 1)
        self.lotes = [
            fefo.LoteDisponible("A", "L", d, d + timedelta(10), 8.0, 50),
            fefo.LoteDisponible("B", "L", d + timedelta(1), d + timedelta(11), 2.0, 50),  # sufrió excursión
            fefo.LoteDisponible("C", "L", d + timedelta(2), d + timedelta(12), 9.5, 50),
        ]

    def test_fifo(self):
        r = fefo.asignar(self.lotes, 60, fefo.FIFO)
        self.assertEqual([a.lote for a in r.asignaciones], ["A", "B"])

    def test_fefo_dinamico_prioriza_menor_vida_y_respeta_minimo(self):
        r = fefo.asignar(self.lotes, 60, fefo.FEFO_DINAMICO, vida_min_cliente=0)
        self.assertEqual([a.lote for a in r.asignaciones], ["B", "A"])
        r = fefo.asignar(self.lotes, 60, fefo.FEFO_DINAMICO, vida_min_cliente=5)
        self.assertEqual([a.lote for a in r.asignaciones], ["A", "C"])
        self.assertEqual(r.descartados[0]["lote"], "B")


class PruebasGs1(unittest.TestCase):
    def test_digito(self):
        self.assertEqual(gs1.digito_control("629104150021"), 3)  # ejemplo GS1
        self.assertTrue(gs1.gtin_valido("6291041500213"))

    def test_digital_link(self):
        url = gs1.digital_link("https://x.ec", "6291041500213", "L1")
        self.assertEqual(url, "https://x.ec/01/06291041500213/10/L1")

    def test_sscc(self):
        s = gs1.sscc("7860000", 1)
        self.assertEqual(len(s), 18)
        self.assertEqual(int(s[-1]), gs1.digito_control(s[:-1]))


class PruebasSimulacion(unittest.TestCase):
    def test_fefo_dinamico_reduce_merma(self):
        lotes, pedidos = [], []
        for d in range(28):
            real = 10 if d % 4 else 4  # uno de cada cuatro lotes sufrió excursión
            lotes.append(simulacion.LoteSim(f"L{d}", "leche", d, 100, 10, real))
            pedidos.append(simulacion.PedidoSim(d, "leche", 90, 3))
        res = {r["politica"]: r for r in simulacion.comparar(lotes, pedidos)}
        self.assertLess(res["fefo_dinamico"]["merma_total"], res["fifo"]["merma_total"])


class PruebasEstadistica(unittest.TestCase):
    def test_sus(self):
        self.assertEqual(puntaje_sus([5, 1] * 5), 100.0)
        self.assertEqual(puntaje_sus([3] * 10), 50.0)

    def test_welch(self):
        r = welch([30, 35, 28, 40, 33], [2, 3, 2.5, 4, 3])
        self.assertLess(r["p"], 0.01)


if __name__ == "__main__":
    unittest.main()


class PruebasCalidad(unittest.TestCase):
    def test_reglas(self):
        from .calidad import evaluar
        self.assertEqual(evaluar({"densidad": 1.030, "acidez_dornic": 15, "grasa_pct": 3.5})["decision"], "aceptar")
        self.assertEqual(evaluar({"antibioticos": True})["decision"], "rechazar")
        self.assertEqual(evaluar({"grasa_pct": 2.7})["decision"], "revisar")
