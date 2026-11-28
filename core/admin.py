from django.contrib import admin

from .models import RegistroAuditoria, TokenAPI


@admin.register(TokenAPI)
class TokenAPIAdmin(admin.ModelAdmin):
    list_display = ("nombre", "alcances", "activo", "ultimo_uso", "clave")
    list_filter = ("activo",)


@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    list_display = ("fecha", "actor", "tipo_actor", "accion", "objeto", "resultado")
    list_filter = ("tipo_actor", "resultado", "accion")
    search_fields = ("actor", "accion", "objeto")
    readonly_fields = [f.name for f in RegistroAuditoria._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
