"""
Suscriptor MQTT → base de datos (alternativa a Node-RED).

    python manage.py escuchar_mqtt

Tópico por defecto: upec/lacteos/+/temperatura (configurable con MQTT_TOPICO).
Acepta cargas JSON de ESP32, Node-RED o Vento, por ejemplo:
  {"sensor":"CAM-01","t":4.2,"h":80}   o   {"device":"smart-dairy-frio","temperature":4.2}
Si la carga es un número, el sensor se toma del segundo nivel del tópico.
"""
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from lacteos import servicios
from lacteos.api import normalizar_lectura


class Command(BaseCommand):
    help = "Escucha lecturas de temperatura por MQTT y las registra como eventos de los lotes"

    def handle(self, *args, **o):
        try:
            import paho.mqtt.client as mqtt
        except ImportError as exc:
            raise CommandError("Instale paho-mqtt: pip install paho-mqtt") from exc
        cfg = settings.MQTT

        def al_conectar(cliente, userdata, flags, rc, *extra):
            cliente.subscribe(cfg["topico"])
            self.stdout.write(self.style.SUCCESS(f"Conectado a {cfg['host']}:{cfg['puerto']} · {cfg['topico']}"))

        def al_mensaje(cliente, userdata, msg):
            try:
                texto = msg.payload.decode().strip()
                try:
                    datos = json.loads(texto)
                except json.JSONDecodeError:
                    datos = texto
                if not isinstance(datos, dict):
                    partes = msg.topic.split("/")
                    datos = {"sensor": partes[2] if len(partes) > 2 else partes[-1], "t": float(datos)}
                l = normalizar_lectura(datos)
                servicios.registrar_lectura(l["sensor"], l["t"], l["ts"], l["h"])
                self.stdout.write(f"{msg.topic} → {l['sensor']} {l['t']} °C")
            except Exception as exc:
                self.stderr.write(f"Mensaje descartado ({msg.topic}): {exc}")

        try:
            cliente = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        except AttributeError:  # paho-mqtt < 2.0
            cliente = mqtt.Client()
        if cfg["usuario"]:
            cliente.username_pw_set(cfg["usuario"], cfg["clave"])
        cliente.on_connect = al_conectar
        cliente.on_message = al_mensaje
        cliente.connect(cfg["host"], cfg["puerto"], 60)
        cliente.loop_forever()
