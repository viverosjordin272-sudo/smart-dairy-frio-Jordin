/*
  Smart Dairy Frío · Nodo de temperatura para tanque, cámara o vehículo
  ESP32 + sensor DS18B20 (sonda impermeable) + LED de alarma
  Publica por MQTT cada INTERVALO_MS:  upec/lacteos/<SENSOR>/temperatura
  Carga: {"sensor":"CAM-01","t":4.25,"rssi":-61,"ts":<epoch>}

  Bibliotecas (Arduino IDE → Gestor de bibliotecas):
    - PubSubClient (Nick O'Leary)
    - OneWire, DallasTemperature
  Conexión DS18B20: rojo→3V3, negro→GND, amarillo→GPIO4 con resistencia 4,7 kΩ a 3V3.
  LED de alarma: GPIO2 (LED integrado) se enciende si T > T_MAX.
*/
#include <WiFi.h>
#include <PubSubClient.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <time.h>

// ---------- Configuración (editar) ----------
const char* WIFI_SSID    = "UPEC-IOT";
const char* WIFI_CLAVE   = "cambiar";
const char* MQTT_HOST    = "192.168.1.50";   // PC con Mosquitto, o broker de su plataforma (p. ej. Vento)
const int   MQTT_PUERTO  = 1883;
const char* MQTT_USUARIO = "";
const char* MQTT_CLAVE   = "";
const char* SENSOR       = "CAM-01";         // código del sensor en el aplicativo
const float T_MAX        = 6.0;              // umbral local de alarma
const unsigned long INTERVALO_MS = 5UL * 60UL * 1000UL;  // 5 minutos (plan de datos, tabla 1.3)
// ---------------------------------------------

#define PIN_SONDA 4
#define PIN_LED   2
OneWire bus(PIN_SONDA);
DallasTemperature sondas(&bus);
WiFiClient red;
PubSubClient mqtt(red);
char topico[64];
unsigned long ultimo = 0;
bool primera = true;

// Búfer: guarda lecturas si se pierde la conexión (hasta 48 = 4 h a 5 min)
struct Lectura { float t; time_t ts; };
Lectura bufer[48];
int nBufer = 0;

void conectarWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.begin(WIFI_SSID, WIFI_CLAVE);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
  if (WiFi.status() == WL_CONNECTED) configTime(-5 * 3600, 0, "pool.ntp.org");  // Ecuador UTC-5
}

void conectarMqtt() {
  if (mqtt.connected() || WiFi.status() != WL_CONNECTED) return;
  String id = String("esp32-") + SENSOR;
  mqtt.connect(id.c_str(), MQTT_USUARIO, MQTT_CLAVE);
}

bool publicar(float t, time_t ts) {
  char carga[128];
  snprintf(carga, sizeof(carga), "{\"sensor\":\"%s\",\"t\":%.2f,\"rssi\":%d,\"ts\":%ld}",
           SENSOR, t, WiFi.RSSI(), (long)ts);
  return mqtt.publish(topico, carga);
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_LED, OUTPUT);
  sondas.begin();
  snprintf(topico, sizeof(topico), "upec/lacteos/%s/temperatura", SENSOR);
  mqtt.setServer(MQTT_HOST, MQTT_PUERTO);
  conectarWifi();
  conectarMqtt();
}

void loop() {
  conectarWifi();
  conectarMqtt();
  mqtt.loop();
  if (primera || millis() - ultimo >= INTERVALO_MS) {
    primera = false;
    ultimo = millis();
    sondas.requestTemperatures();
    float t = sondas.getTempCByIndex(0);
    if (t == DEVICE_DISCONNECTED_C) { Serial.println("Sonda desconectada"); return; }
    digitalWrite(PIN_LED, t > T_MAX ? HIGH : LOW);
    time_t ahora = time(nullptr);
    if (mqtt.connected()) {
      while (nBufer > 0 && publicar(bufer[nBufer - 1].t, bufer[nBufer - 1].ts)) nBufer--;  // vacía pendientes
      if (!publicar(t, ahora) && nBufer < 48) bufer[nBufer++] = {t, ahora};
    } else if (nBufer < 48) {
      bufer[nBufer++] = {t, ahora};
    }
    Serial.printf("%s %.2f C (pendientes %d)\n", SENSOR, t, nBufer);
  }
}
