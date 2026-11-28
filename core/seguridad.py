"""Autenticación de la API por token con alcances (mínimo privilegio)."""
import functools

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import TokenAPI


def _token_de(request):
    cab = request.headers.get("Authorization", "")
    if cab.lower().startswith("token "):
        return cab.split(" ", 1)[1].strip()
    return request.headers.get("X-API-Key") or request.GET.get("token")


def requiere_alcance(alcance):
    """Permite el acceso con un token que tenga ``alcance`` o con un usuario
    del personal autenticado en la sesión web."""
    def deco(vista):
        @csrf_exempt
        @functools.wraps(vista)
        def envoltura(request, *args, **kwargs):
            clave = _token_de(request)
            if clave:
                token = TokenAPI.objects.filter(clave=clave, activo=True).first()
                if not token or not token.tiene(alcance):
                    return JsonResponse({"error": f"Token sin el alcance '{alcance}'"}, status=403)
                TokenAPI.objects.filter(pk=token.pk).update(ultimo_uso=timezone.now())
                request.actor = f"token:{token.nombre}"
                request.tipo_actor = "agente" if alcance == "agente" else "api"
                return vista(request, *args, **kwargs)
            if request.user.is_authenticated and request.user.is_staff:
                request.actor = request.user.username
                request.tipo_actor = "usuario"
                return vista(request, *args, **kwargs)
            return JsonResponse({"error": "Autenticación requerida (Authorization: Token <clave>)"}, status=401)
        return envoltura
    return deco
