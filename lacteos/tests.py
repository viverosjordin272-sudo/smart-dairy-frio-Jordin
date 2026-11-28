"""Pruebas funcionales y de integración del módulo (python manage.py test lacteos)."""
import json
from datetime import timedelta

from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.utils import timezone

from core.models import RegistroAuditoria, TokenAPI
from lacteos import agente, servicios
from lacteos import models as m
from lacteos.nucleo import gs1


class Base(TestCase):
    def setUp(self):
        self.hato = m.Proveedor.objects.create(codigo="HATO-UPEC", nombre="Hato", tipo="hato_upec")
        self.animal = m.Animal.objects.create(codigo="EC-1", proveedor=self.hato)
        self.tanque = m.Sensor.objects.create(codigo="TQ-01", nombre="Tanque", ubicacion="tanque")
        self.camara = m.Sensor.objects.create(codigo="CAM-01", codigo_externo="smart-dairy-frio",
                                              nombre="Cámara", ubicacion="camara")
        self.prod = m.Producto.objects.create(codigo="LP1L", nombre="Leche 1 L", tipo="leche",
                                              gtin=gs1.completar_gtin("786000000001"), litros_leche_por_unidad=1,
                                              vida_util_ref_dias=10, vida_min_despacho_dias=3)
        self.cliente = m.Cliente.objects.create(codigo="CLI", nombre="Tienda", tipo="tienda", vida_min_requerida_dias=3)
        self.cedi = m.Cliente.objects.create(codigo="CEDI", nombre="CEDI", tipo="cedi", vida_min_requerida_dias=5)
        t = timezone.now() - timedelta(days=2)
        o = m.Ordeno.objects.create(animal=self.animal, fecha_hora=t - timedelta(hours=1), litros=10)
        self.entrega = m.EntregaLeche.objects.create(proveedor=self.hato, fecha_hora_llegada=t, litros=300,
                                                     sensor_tanque=self.tanque, estado="aceptada")
        self.entrega.ordenos.add(o)
        self.lote = servicios.crear_lote(self.prod, 100, [(self.entrega, 100)], t + timedelta(hours=1),
                                         sensor_camara=self.camara)
        self.resp = User.objects.create_user("resp", password="x", is_staff=True)
        self.resp.user_permissions.add(Permission.objects.get(codename="change_propuestaagente"))
        self.oper = User.objects.create_user("oper", password="x", is_staff=True)


class PruebasTrazabilidad(Base):
    def test_genealogia_hasta_el_animal(self):
        tr = servicios.trazabilidad(self.lote)
        self.assertEqual(tr["animales"][0]["codigo"], "EC-1")
        self.assertTrue(tr["origen_completo"])
        self.assertTrue(gs1.gtin_valido(self.prod.gtin))
        self.assertIn("/01/0", self.lote.url_procedencia)

    def test_pagina_publica_gs1(self):
        r = self.client.get(f"/01/{gs1.gtin14(self.prod.gtin)}/10/{self.lote.codigo}")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, self.prod.nombre)


class PruebasVidaUtil(Base):
    def test_excursion_reduce_vida_y_genera_alerta(self):
        servicios.recalcular_vida_lote(self.lote)
        antes = self.lote.vida_restante_dias
        ahora = timezone.now()
        for k in range(24):  # 2 h a 12 °C
            m.LecturaTemperatura.objects.create(sensor=self.camara, fecha_hora=ahora - timedelta(hours=3) + timedelta(minutes=5 * k),
                                                temperatura=12.0, fuera_rango=True)
        servicios.recalcular_vida_lote(self.lote)
        self.assertLess(self.lote.vida_restante_dias, antes)
        servicios.registrar_lectura("smart-dairy-frio", 11.0)  # id externo (Vento)
        self.assertTrue(m.Alerta.objects.filter(tipo="excursion", sensor=self.camara).exists())


class PruebasApi(Base):
    def setUp(self):
        super().setUp()
        self.tok_s = TokenAPI.objects.create(nombre="s", alcances="sensores").clave
        self.tok_a = TokenAPI.objects.create(nombre="a", alcances="agente").clave
        self.tok_i = TokenAPI.objects.create(nombre="i", alcances="integracion").clave

    def post(self, url, datos, tok):
        return self.client.post(url, json.dumps(datos), content_type="application/json", HTTP_AUTHORIZATION=f"Token {tok}")

    def test_lecturas_varios_formatos(self):
        r = self.post("/api/lecturas/", [{"sensor": "CAM-01", "t": 4.2}, {"device": "smart-dairy-frio", "temperature": 4.4,
                                                                           "timestamp": 1764072000}], self.tok_s)
        self.assertEqual(r.json()["registradas"], 2)

    def test_minimo_privilegio(self):
        r = self.post("/api/agente/propuestas/", {"pedido": "X"}, self.tok_s)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.post("/api/lecturas/", "{}", content_type="application/json").status_code, 401)

    def test_contrato_entrega_y_pedido(self):
        r = self.post("/api/contratos/entrega-leche/", {"version": "1.0", "tipo": "entrega_leche", "proveedor": "HATO-UPEC",
                                                        "fecha_hora": timezone.now().isoformat(), "litros": 20,
                                                        "ordenos": [{"animal": "EC-1", "litros": 10}]}, self.tok_i)
        self.assertEqual(r.status_code, 201)
        r = self.post("/api/pedidos/", {"cliente": "CLI", "lineas": [{"producto": "LP1L", "cantidad": 10}]}, self.tok_i)
        self.assertEqual(r.status_code, 201)


class PruebasAgente(Base):
    def test_propuesta_requiere_aprobacion_humana(self):
        servicios.recalcular_vida_lote(self.lote)
        p = m.Pedido.objects.create(cliente=self.cliente)
        m.PedidoLinea.objects.create(pedido=p, producto=self.prod, cantidad=30)
        prop = agente.generar_propuesta(p, usar_llm=False)
        self.assertEqual(prop.estado, "pendiente")
        self.assertFalse(m.Despacho.objects.exists())
        with self.assertRaises(PermissionError):
            agente.aprobar(prop, self.oper)
        d = agente.aprobar(prop, self.resp)
        self.assertEqual(d.unidades, 30)
        self.assertEqual(self.lote.stock, 70)
        self.assertTrue(RegistroAuditoria.objects.filter(accion="aprobar_propuesta").exists())

    def test_guardas_bloquean_lote_con_poca_vida(self):
        self.lote.vida_restante_dias = 2.0
        self.lote.save()
        p = m.Pedido.objects.create(cliente=self.cedi)  # exige 5 días
        m.PedidoLinea.objects.create(pedido=p, producto=self.prod, cantidad=10)
        validas, bloqueadas = agente.validar(p, [{"lote": self.lote.codigo, "cantidad": 10}])
        self.assertEqual(validas, [])
        self.assertIn("vida restante", bloqueadas[0]["motivo"])


class PruebasWeb(Base):
    def test_paginas_principales(self):
        self.client.force_login(User.objects.create_superuser("adm", "a@a.ec", "x"))
        for url in ["/", "/ordenos/", "/entregas/", "/lotes/", f"/lotes/{self.lote.codigo}/", "/trazabilidad/",
                    "/inventario/", "/sensores/", "/pedidos/", "/propuestas/", "/despachos/", "/alertas/",
                    "/reclamos/", "/mapa/", "/analitica/", "/experimentos/", "/asistente/", "/guia/recepcion/",
                    "/guia/retiro/", "/auditoria/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_chatbot(self):
        self.client.force_login(self.resp)
        r = self.client.post("/asistente/api/", json.dumps({"mensaje": "temperatura de la cámara"}),
                             content_type="application/json")
        self.assertIn("Cámara", r.json()["respuesta"])
        r = self.client.post("/asistente/api/", json.dumps({"mensaje": f"rastrea el lote {self.lote.codigo}"}),
                             content_type="application/json")
        self.assertIn("Hato", r.json()["respuesta"])
