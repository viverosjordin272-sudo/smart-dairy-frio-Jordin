from django.conf import settings


def globales(request):
    datos = {"PLANTA": settings.PLANTA, "LLM_ACTIVO": bool(settings.ANTHROPIC_API_KEY)}
    if getattr(request, "user", None) and request.user.is_authenticated:
        from .models import Alerta
        datos["ALERTAS_ABIERTAS"] = Alerta.objects.filter(atendida=False).count()
    return datos
