"""
Simulador de sensores para demostraciones sin hardware.

    python manage.py simular_sensores --intervalo 10
    python manage.py simular_sensores --excursion CAM-01   # fuerza una excursión

Registra lecturas en tiempo real por el mismo camino que el ESP32
(servicios.registrar_lectura), por lo que dispara alertas y recálculos.
"""
import random
import time

from django.core.management.base import BaseCommand

from lacteos import models as m
from lacteos import servicios


class Command(BaseCommand):
    help = "Genera lecturas de temperatura simuladas en tiempo real"

    def add_arguments(self, parser):
        parser.add_argument("--intervalo", type=int, default=30, help="segundos entre lecturas")
        parser.add_argument("--excursion", default="", help="código de sensor que sufrirá una excursión")
        parser.add_argument("--veces", type=int, default=0, help="0 = sin fin")

    def handle(self, *args, **o):
        n = 0
        while True:
            for s in m.Sensor.objects.filter(activo=True).exclude(ubicacion="vehiculo"):
                t = 3.8 + random.gauss(0, 0.3)
                if s.codigo == o["excursion"]:
                    t = 9.5 + random.gauss(0, 0.5)
                servicios.registrar_lectura(s.codigo, round(t, 2))
                self.stdout.write(f"{s.codigo}: {t:.2f} °C")
            n += 1
            if o["veces"] and n >= o["veces"]:
                break
            time.sleep(o["intervalo"])
