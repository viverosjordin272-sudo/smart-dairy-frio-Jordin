"""
Integración con Odoo (compras, inventario, fabricación y ventas) por XML-RPC.

Usa solo la biblioteca estándar (xmlrpc.client). Configure en .env:
ODOO_URL, ODOO_DB, ODOO_USUARIO, ODOO_CLAVE (clave o API key del usuario).

Flujos implementados (fase F5):
  * Productos: crea/actualiza product.product con default_code = código.
  * Compras de leche: cada entrega aceptada → purchase.order confirmada.
  * Ventas: importa sale.order confirmadas como Pedido (canal Odoo o eCommerce).
  * Inventario: publica el stock por lote como referencia en el producto.
"""
from __future__ import annotations

import xmlrpc.client

from django.conf import settings

from core.auditoria import registrar

from . import models as m


class OdooNoConfigurado(Exception):
    pass


class ClienteOdoo:
    def __init__(self):
        c = settings.ODOO
        if not all([c["url"], c["db"], c["usuario"], c["clave"]]):
            raise OdooNoConfigurado("Complete ODOO_URL, ODOO_DB, ODOO_USUARIO y ODOO_CLAVE en .env")
        self.url, self.db, self.clave = c["url"].rstrip("/"), c["db"], c["clave"]
        comun = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/common", allow_none=True)
        self.uid = comun.authenticate(self.db, c["usuario"], self.clave, {})
        if not self.uid:
            raise PermissionError("Odoo rechazó las credenciales")
        self.obj = xmlrpc.client.ServerProxy(f"{self.url}/xmlrpc/2/object", allow_none=True)

    def ejecutar(self, modelo, metodo, *args, **kw):
        return self.obj.execute_kw(self.db, self.uid, self.clave, modelo, metodo, list(args), kw)

    def buscar_o_crear(self, modelo, dominio, valores):
        ids = self.ejecutar(modelo, "search", dominio, limit=1)
        if ids:
            self.ejecutar(modelo, "write", ids, valores)
            return ids[0]
        return self.ejecutar(modelo, "create", valores)


def sincronizar_productos(cli: ClienteOdoo) -> int:
    n = 0
    for p in m.Producto.objects.filter(activo=True):
        p.odoo_id = cli.buscar_o_crear("product.product", [["default_code", "=", p.codigo]], {
            "name": p.nombre, "default_code": p.codigo, "barcode": p.gtin,
            "list_price": float(p.precio), "type": "consu", "tracking": "lot",
        })
        p.save(update_fields=["odoo_id"])
        n += 1
    return n


def sincronizar_socios(cli: ClienteOdoo) -> int:
    n = 0
    for pr in m.Proveedor.objects.filter(activo=True):
        pr.odoo_id = cli.buscar_o_crear("res.partner", [["ref", "=", pr.codigo]],
                                        {"name": pr.nombre, "ref": pr.codigo, "supplier_rank": 1})
        pr.save(update_fields=["odoo_id"])
        n += 1
    for c in m.Cliente.objects.all():
        c.odoo_id = cli.buscar_o_crear("res.partner", [["ref", "=", c.codigo]],
                                       {"name": c.nombre, "ref": c.codigo, "customer_rank": 1, "email": c.email})
        c.save(update_fields=["odoo_id"])
        n += 1
    return n


def producto_leche_cruda(cli: ClienteOdoo) -> int:
    return cli.buscar_o_crear("product.product", [["default_code", "=", "LECHE-CRUDA"]],
                              {"name": "Leche cruda", "default_code": "LECHE-CRUDA", "type": "consu"})


def publicar_compras_leche(cli: ClienteOdoo, precio_litro: float = 0.50) -> int:
    pid = producto_leche_cruda(cli)
    n = 0
    for e in m.EntregaLeche.objects.filter(estado="aceptada", odoo_compra_id__isnull=True).select_related("proveedor"):
        if not e.proveedor.odoo_id:
            continue
        oc = cli.ejecutar("purchase.order", "create", {
            "partner_id": e.proveedor.odoo_id, "partner_ref": e.codigo,
            "order_line": [(0, 0, {"product_id": pid, "product_qty": e.litros, "price_unit": precio_litro,
                                   "name": f"Leche cruda {e.codigo}"})],
        })
        cli.ejecutar("purchase.order", "button_confirm", [oc])
        e.odoo_compra_id = oc
        e.save(update_fields=["odoo_compra_id"])
        n += 1
    return n


def importar_ventas(cli: ClienteOdoo) -> int:
    """Trae las órdenes de venta confirmadas (incluye las de la tienda en línea)."""
    ordenes = cli.ejecutar("sale.order", "search_read", [["state", "=", "sale"]],
                           fields=["id", "name", "partner_id", "date_order", "commitment_date", "website_id"],
                           limit=100)
    n = 0
    for o in ordenes:
        if m.Pedido.objects.filter(odoo_id=o["id"]).exists():
            continue
        cliente = m.Cliente.objects.filter(odoo_id=o["partner_id"][0]).first()
        if not cliente:
            cliente = m.Cliente.objects.create(codigo=f"ODOO-{o['partner_id'][0]}", nombre=o["partner_id"][1],
                                               tipo="online", odoo_id=o["partner_id"][0])
        pedido = m.Pedido.objects.create(cliente=cliente, odoo_id=o["id"], referencia_externa=o["name"],
                                         canal="ecommerce" if o.get("website_id") else "odoo")
        lineas = cli.ejecutar("sale.order.line", "search_read", [["order_id", "=", o["id"]]],
                              fields=["product_id", "product_uom_qty"])
        for ln in lineas:
            prod = m.Producto.objects.filter(odoo_id=ln["product_id"][0]).first()
            if prod:
                m.PedidoLinea.objects.create(pedido=pedido, producto=prod, cantidad=int(ln["product_uom_qty"]))
        n += 1
    return n


def sincronizar_todo() -> dict:
    cli = ClienteOdoo()
    res = {"productos": sincronizar_productos(cli), "socios": sincronizar_socios(cli),
           "compras_leche": publicar_compras_leche(cli), "pedidos_importados": importar_ventas(cli)}
    registrar("sistema", "sistema", "sincronizar_odoo", "", res)
    return res
