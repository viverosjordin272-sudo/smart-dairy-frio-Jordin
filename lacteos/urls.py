from django.urls import path

from . import views

app_name = "lacteos"

urlpatterns = [
    path("", views.tablero, name="tablero"),
    path("ordenos/", views.ordenos, name="ordenos"),
    path("entregas/", views.entregas, name="entregas"),
    path("entregas/<int:pk>/", views.entrega_detalle, name="entrega"),
    path("entregas/<int:pk>/decidir/", views.entrega_decidir, name="entrega_decidir"),
    path("lotes/", views.lotes, name="lotes"),
    path("lotes/orden/nueva/", views.orden_nueva, name="orden_nueva"),
    path("lotes/<str:codigo>/", views.lote_detalle, name="lote"),
    path("lotes/<str:codigo>/etiqueta/", views.etiqueta, name="etiqueta"),
    path("trazabilidad/", views.trazabilidad, name="trazabilidad"),
    path("inventario/", views.inventario, name="inventario"),
    path("inventario/recalcular/", views.recalcular, name="recalcular"),
    path("sensores/", views.sensores, name="sensores"),
    path("pedidos/", views.pedidos, name="pedidos"),
    path("pedidos/<str:codigo>/proponer/", views.pedido_proponer, name="pedido_proponer"),
    path("pedidos/<str:codigo>/manual/", views.pedido_manual, name="pedido_manual"),
    path("propuestas/", views.propuestas, name="propuestas"),
    path("propuestas/<str:codigo>/", views.propuesta_detalle, name="propuesta"),
    path("despachos/", views.despachos, name="despachos"),
    path("despachos/<str:codigo>/", views.despacho_detalle, name="despacho"),
    path("alertas/", views.alertas, name="alertas"),
    path("reclamos/", views.reclamos, name="reclamos"),
    path("mapa/", views.mapa, name="mapa"),
    path("analitica/", views.analitica, name="analitica"),
    path("experimentos/", views.experimentos, name="experimentos"),
    path("asistente/", views.asistente, name="asistente"),
    path("asistente/api/", views.asistente_api, name="asistente_api"),
    path("guia/recepcion/", views.guia_recepcion, name="guia_recepcion"),
    path("guia/retiro/", views.guia_retiro, name="guia_retiro"),
    path("auditoria/", views.auditoria, name="auditoria"),
]
