"""Página pública de procedencia (destino del QR GS1 Digital Link). No requiere sesión."""
from django.shortcuts import get_object_or_404, render

from . import models as m
from .nucleo import gs1


def _render(request, lote):
    p = lote.producto
    origen = []
    for c in lote.consumos.select_related("entrega__proveedor"):
        pr = c.entrega.proveedor
        origen.append({"proveedor": pr.nombre, "tipo": pr.get_tipo_display(), "lat": pr.latitud, "lon": pr.longitud,
                       "fecha": c.entrega.fecha_hora_llegada,
                       "animales": sorted({o.animal.codigo for o in c.entrega.ordenos.select_related("animal")})})
    return render(request, "lacteos/procedencia.html", {
        "lote": lote, "p": p, "origen": origen,
        "calidad_ok": all(a.aprobado for a in m.AnalisisCalidad.objects.filter(entrega__consumos__lote=lote)),
        "retirado": lote.estado == m.Lote.Estado.RETIRADO,
    })


def procedencia(request, codigo):
    return _render(request, get_object_or_404(m.Lote.objects.select_related("producto"), codigo=codigo))


def procedencia_gs1(request, gtin, lote):
    candidatos = {gs1.gtin14(gtin), gtin.lstrip("0")}
    obj = get_object_or_404(m.Lote.objects.select_related("producto"), codigo=lote)
    if gs1.gtin14(obj.producto.gtin) not in candidatos and obj.producto.gtin not in candidatos:
        return render(request, "lacteos/procedencia.html", {"error": "El GTIN no corresponde al lote"}, status=404)
    return _render(request, obj)
