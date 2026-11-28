from django.contrib import admin

from . import models as m


class ConsumoInline(admin.TabularInline):
    model = m.ConsumoLeche
    extra = 0


class EtapaInline(admin.TabularInline):
    model = m.EtapaLote
    extra = 0


class LineaPedidoInline(admin.TabularInline):
    model = m.PedidoLinea
    extra = 1


class LineaDespachoInline(admin.TabularInline):
    model = m.DespachoLinea
    extra = 0


@admin.register(m.Lote)
class LoteAdmin(admin.ModelAdmin):
    list_display = ("codigo", "producto", "fecha_elaboracion", "cantidad_producida", "estado", "vida_restante_dias",
                    "metodo_vida")
    list_filter = ("producto", "estado", "metodo_vida")
    search_fields = ("codigo",)
    inlines = [ConsumoInline, EtapaInline]


@admin.register(m.Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ("codigo", "cliente", "canal", "fecha", "estado")
    list_filter = ("canal", "estado")
    inlines = [LineaPedidoInline]


@admin.register(m.Despacho)
class DespachoAdmin(admin.ModelAdmin):
    list_display = ("codigo", "cliente", "politica", "origen_decision", "fecha_programada", "estado", "km", "a_tiempo")
    list_filter = ("politica", "origen_decision", "estado")
    inlines = [LineaDespachoInline]


@admin.register(m.EntregaLeche)
class EntregaAdmin(admin.ModelAdmin):
    list_display = ("codigo", "proveedor", "fecha_hora_llegada", "litros", "temperatura_llegada", "estado")
    list_filter = ("estado", "proveedor")
    filter_horizontal = ("ordenos",)


@admin.register(m.LecturaTemperatura)
class LecturaAdmin(admin.ModelAdmin):
    list_display = ("sensor", "fecha_hora", "temperatura", "humedad", "fuera_rango")
    list_filter = ("sensor", "fuera_rango")
    date_hierarchy = "fecha_hora"


@admin.register(m.Sensor)
class SensorAdmin(admin.ModelAdmin):
    list_display = ("codigo", "codigo_externo", "nombre", "ubicacion", "temp_min", "temp_max", "ultima_temperatura",
                    "ultima_lectura")


for modelo in [m.Proveedor, m.Potrero, m.Animal, m.Ordeno, m.Producto, m.OrdenProduccion, m.AnalisisCalidad,
               m.EnsayoVidaUtil, m.Alerta, m.MovimientoInventario, m.ConteoFisico, m.Cliente, m.Vehiculo,
               m.PropuestaAgente, m.PuntoGPS, m.Reclamo, m.RetiroLote, m.SimulacroRastreo, m.EvaluacionSUS]:
    admin.site.register(modelo)
