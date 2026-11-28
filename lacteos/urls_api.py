from django.urls import path

from . import api

urlpatterns = [
    path("salud/", api.salud),
    path("lecturas/", api.lecturas),
    path("contratos/entrega-leche/", api.contrato_entrega_leche),
    path("despachos/<str:codigo>/contrato/", api.contrato_despacho),
    path("lotes/", api.lotes),
    path("lotes/<str:codigo>/", api.lote_detalle),
    path("lotes/<str:codigo>/trazabilidad/", api.lote_trazabilidad),
    path("pedidos/", api.crear_pedido),
    path("alertas/", api.alertas),
    path("alertas/<int:pk>/notificada/", api.alerta_notificada),
    path("kpis/", api.kpis),
    path("agente/inventario/", api.agente_inventario),
    path("agente/pedidos/", api.agente_pedidos),
    path("agente/propuestas/", api.agente_proponer),
    path("export/<str:tabla>.csv", api.exportar),
]
