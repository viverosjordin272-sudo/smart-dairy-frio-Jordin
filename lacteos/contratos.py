"""Validación del contrato de entrada «leche del centro → planta» (v1.0)."""
from django.utils.dateparse import parse_datetime

from . import models as m

CAMPOS_OBLIGATORIOS = ["version", "tipo", "proveedor", "fecha_hora", "litros"]


def recibir_entrega_leche(d: dict) -> m.EntregaLeche:
    faltan = [c for c in CAMPOS_OBLIGATORIOS if c not in d]
    if faltan:
        raise ValueError(f"Faltan campos: {', '.join(faltan)}")
    if d["tipo"] != "entrega_leche" or str(d["version"]).split(".")[0] != "1":
        raise ValueError("Se esperaba tipo=entrega_leche, version 1.x")
    litros = float(d["litros"])
    if not (0 < litros < 20000):
        raise ValueError("Litros fuera de rango")
    fecha = parse_datetime(d["fecha_hora"])
    if fecha is None:
        raise ValueError("fecha_hora debe ser ISO 8601")
    proveedor = m.Proveedor.objects.get(codigo=d["proveedor"])
    sensor = m.Sensor.objects.filter(codigo=d.get("sensor_tanque")).first() if d.get("sensor_tanque") else None
    e = m.EntregaLeche.objects.create(proveedor=proveedor, fecha_hora_llegada=fecha, litros=litros,
                                      temperatura_llegada=d.get("temperatura_c"), sensor_tanque=sensor)
    ids = []
    for o in d.get("ordenos", []):
        animal = m.Animal.objects.get(codigo=o["animal"])
        ordeno = m.Ordeno.objects.create(animal=animal, fecha_hora=parse_datetime(o["fecha_hora"]) or fecha,
                                         turno=o.get("turno", "am"), litros=float(o["litros"]))
        ids.append(ordeno.id)
    if ids:
        e.ordenos.set(ids)
    return e
