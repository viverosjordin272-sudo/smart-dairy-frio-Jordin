# Smart Dairy Frío · Digitalización de la cadena de suministro láctea

**Proyecto 1 · TIC's Aplicadas a la Logística · UPEC · Logística y Transporte · PAO 2026B**
Planta de Lácteos de la UPEC, abastecida con leche del hato del centro experimental.
**Eje de innovación:** vida útil dinámica. La temperatura registrada en acopio, proceso, cámara y transporte estima la vida restante de cada lote, y el despacho prioriza por esa vida (**FEFO dinámico**), no solo por la fecha de elaboración.

---

## 1. Qué incluye el aplicativo (requisitos de la actividad)

| Requisito de la actividad | Dónde está en el aplicativo |
|---|---|
| Trazabilidad con identificadores | Arete por animal → ordeño → entrega de leche → lote → despacho → cliente. QR **GS1 Digital Link** por lote (`/01/<GTIN>/10/<lote>`), cadena GS1 `(01)(11)(17)(10)`, SSCC por despacho, lector de QR con la cámara (menú *Trazabilidad*), etiquetas imprimibles y página pública de procedencia |
| Chatbot | Burbuja en todas las páginas y menú *Chatbot y voz*: rastrea lotes, stock, lotes en riesgo, temperaturas, alertas, KPI y propone despachos |
| Agentes guiados | *Recepción guiada* (llegada → análisis → recomendación de aceptar o rechazar con reglas de calidad), *Retiro guiado* (clientes afectados y cronómetro de retiro) y *Agente de despacho* (FEFO dinámico, guardas de seguridad y **aprobación humana**) |
| Control por voz | Botón **Voz** en la barra superior: comandos hablados en español («temperatura de la cámara», «abrir inventario») con respuesta leída en voz alta (Web Speech API, Chrome o Edge) |
| APIs | API REST con tokens por alcance (mínimo privilegio): sensores, contratos, pedidos, agente, KPI y exportación CSV. Pruebas listas en `pruebas_api/api_lacteos.http` |
| Sistema de analítica de datos | Tablero con KPI de los 7 eslabones, *Analítica* (gráficos), *Experimentos E1–E3 y SUS*, exportación a Power BI (CSV o vistas MySQL) y script `analitica/analisis_experimentos.py` |
| Sistema ERP | Integración con **Odoo** por XML-RPC: productos, socios, compras de leche (`purchase.order`) y pedidos de venta o eCommerce (`sale.order`) |
| Otros acordes al aplicativo | IoT (ESP32 + MQTT + Node-RED o Vento), alertas automáticas (n8n), modelo predictivo de vida útil (scikit-learn), mapa GIS (Leaflet/QGIS), GPS de despachos, contrato de datos con el CEDI, auditoría |
| Prototipo físico | Nodo ESP32 + DS18B20 en `iot/esp32_smart_dairy_frio/` (tanque, cámara o vehículo) |
| Pruebas de validación con usuarios | Simulacros de rastreo (E1), evaluación del agente (E3), cuestionario SUS integrado; protocolo en `docs/protocolo_validacion_usuarios.md` |

## 2. Arquitectura (capas de la tabla P3)

```mermaid
flowchart LR
  subgraph Captura
    A[ESP32 + DS18B20<br>tanque · cámara · vehículo] -- MQTT --> B[Mosquitto / Vento]
    Q[QR GS1 · aretes · GPS]
  end
  B -- Node-RED o escuchar_mqtt --> API
  subgraph Aplicación Django
    API[API REST con tokens] --> DB[(MySQL)]
    WEB[Interfaz web · chatbot · voz] --> DB
    VU[Vida útil dinámica<br>cinética + ML] --> DB
    AG[Agente de despacho<br>guardas + aprobación] --> DB
  end
  DB <-- XML-RPC --> ODOO[Odoo: compras, inventario,<br>ventas, eCommerce]
  API -- alertas --> N8N[n8n: correo / Telegram]
  DB --> PBI[Power BI]
  MCP[Servidor MCP / LLM] -- solo proponer --> API
  AG -- contrato JSON --> CEDI[CEDI · Proyecto 7]
  Q --> WEB
```

Estructura del repositorio:

```
lacteos_upec/
├── config/                  Configuración Django (settings, urls)
├── core/                    Base común: tokens de API con alcances y auditoría
├── lacteos/
│   ├── models.py            Modelo de datos (sección 1.5.4)
│   ├── servicios.py         Vida útil dinámica, alertas, FEFO, despacho, trazabilidad, KPI, contrato CEDI
│   ├── agente.py            Agente de despacho con mínimo privilegio y aprobación humana (F9)
│   ├── chatbot.py           Chatbot (reglas + LLM opcional) usado también por voz
│   ├── odoo.py              Integración ERP (F5)
│   ├── api.py               API REST (F4–F5)
│   ├── nucleo/              Python puro y probado: vida_util, fefo, gs1, calidad, simulacion (E2), estadística
│   ├── management/commands/ cargar_demo, simular_sensores, escuchar_mqtt, entrenar_vida_util,
│   │                        recalcular_vida_util, sincronizar_odoo, exportar_powerbi
│   └── templates/lacteos/   Interfaz (Bootstrap 5, Chart.js, Leaflet)
├── iot/                     Firmware ESP32 y flujo Node-RED
├── integraciones/           Flujos n8n (alertas, pedidos Odoo)
├── contratos/               Esquemas JSON de los contratos de datos
├── agente_mcp/              Servidor MCP opcional del agente
├── analitica/               Vistas SQL para Power BI y script de análisis estadístico
├── pruebas_api/             Pruebas de la API (REST Client de VS Code)
├── docs/                    Despliegue, validación con usuarios, informe, exposición
└── .vscode/                 Configuración para Visual Studio Code
```

## 3. Abrir y ejecutar en Visual Studio Code (paso a paso)

**Requisitos:** Python 3.11 o superior, Git y Visual Studio Code. MySQL es opcional al inicio, porque el aplicativo arranca con SQLite.

1. Descomprima la carpeta y ábrala en VS Code: **Archivo → Abrir carpeta…** (o doble clic en `lacteos_upec.code-workspace`).
2. Acepte instalar las **extensiones recomendadas** (Python, Pylance, Django, SQLTools, REST Client, PlatformIO).
3. Abra la terminal (**Ctrl + ñ** o **Ver → Terminal**) y cree el entorno virtual:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\activate          # Windows
   # source .venv/bin/activate       # Linux / macOS
   pip install -r requirements.txt   # si mysqlclient falla en Windows: pip install -r requirements-min.txt
   ```
   También puede ejecutar la tarea **Terminal → Ejecutar tarea → «1. Crear entorno virtual e instalar»**.
4. Seleccione el intérprete: **Ctrl + Shift + P → Python: Select Interpreter → .venv**. En Linux o macOS, cambie en `.vscode/settings.json` `Scripts/python.exe` por `bin/python`.
5. Copie `.env.example` como `.env`.
6. Cree la base de datos y cargue la demostración:
   ```powershell
   python manage.py makemigrations core lacteos
   python manage.py migrate
   python manage.py cargar_demo --limpiar
   ```
   Al terminar se imprimen los **usuarios** y los **tokens de API**. Cópielos en `pruebas_api/api_lacteos.http`.
7. Ejecute el servidor con **F5** (configuración *Django: servidor (depurar)*). Así puede poner puntos de interrupción en el código. Sin depurar: `python manage.py runserver`.
8. Abra <http://127.0.0.1:8000> e ingrese con `responsable / responsable123` (puede aprobar despachos), `operador / operador123` o `admin / admin123`.
9. Para ver los sensores «en vivo» sin hardware, ejecute la configuración **Django: simular sensores** o `python manage.py simular_sensores --intervalo 10`. Para provocar una excursión: `--excursion CAM-01`.

> **Visual Studio 2022:** **Archivo → Abrir → Carpeta** y seleccione el entorno `.venv` como intérprete de Python (carga de trabajo «Desarrollo de Python»). Los mismos comandos funcionan en su terminal.

### Usar MySQL con DBeaver
1. En DBeaver cree la base: `CREATE DATABASE lacteos_upec CHARACTER SET utf8mb4;`
2. En `.env`: `DB_ENGINE=mysql` y sus credenciales. Luego ejecute `migrate` y `cargar_demo` otra vez.
3. Para Power BI, ejecute `analitica/vistas_powerbi.sql` en DBeaver.

### GitHub (control de versiones)
```powershell
git init; git add .; git commit -m "Aplicativo Smart Dairy Frío"
git branch -M main; git remote add origin https://github.com/<usuario>/smart-dairy-frio.git; git push -u origin main
```
El archivo `.gitignore` excluye `.env`, `.venv` y la base local.

## 4. Recorrido funcional por eslabón (para la demo y el video)

| Eslabón | Pantalla | Qué mostrar |
|---|---|---|
| 1. Abastecimiento | *Ordeños*, *Mapa GIS* | Registro por arete; proveedores y potreros georreferenciados |
| 2. Recepción | *Recepción guiada* | Llegada → análisis → recomendación del agente → decisión del responsable; tiempo de recepción |
| 3. Producción | *Órdenes y lotes* | Lote vinculado a las entregas de leche; QR GS1 y etiquetas |
| 4. Almacenamiento | *Inventario FEFO dinámico*, *Sensores IoT* | Cambiar la política FIFO / FEFO / FEFO dinámico y ver cómo cambia el orden; conteo físico; merma |
| 5. Distribución | *Pedidos*, *Agente de despacho* | Pedido → propuesta del agente (con acciones bloqueadas) → aprobación humana |
| 6. Transporte | *Despachos y GPS* | Ruta, km, costo, CO₂, temperatura en tránsito, contrato JSON al CEDI |
| 7. Cliente | *Trazabilidad*, página pública, *Retiro guiado* | Escanear el QR con el celular; simulacro de retiro con cronómetro |
| Inteligencia | *Chatbot y voz*, *Analítica*, *Experimentos* | Comandos de voz; KPI; E1–E3; SUS |

## 5. Vida útil dinámica (cómo se calcula)

Modelo cinético Q10 en `lacteos/nucleo/vida_util.py`:

- velocidad relativa `r(T) = Q10^((T − T_ref)/10)`;
- horas equivalentes `H = Σ w_etapa · r(T_i) · Δt_i`, donde la etapa de acopio (leche cruda) pesa `peso_acopio`;
- vida restante `VR = max(0, (1 − H / (24 · VU_ref)) · VU_ref)` días, suponiendo que el lote sigue a T_ref.

Q10, la vida útil de referencia y `peso_acopio` son **supuestos iniciales**. Ajústelos en *Administración → Productos*. En la fase **F8**, con ensayos reales (*Administración → Ensayos de vida útil*), `python manage.py entrenar_vida_util` entrena una regresión Ridge, compara su MAE con el del modelo cinético y guarda `modelos/vida_util.json`. El servidor lo aplica sin necesitar scikit-learn.

## 6. Conectar los sensores (prototipo físico) y la plataforma Vento

**Opción A: ESP32 → Mosquitto → aplicativo**
1. Instale Mosquitto en la PC del laboratorio.
2. Cargue `iot/esp32_smart_dairy_frio/esp32_smart_dairy_frio.ino` con Arduino IDE o PlatformIO. Edite WiFi, la IP del broker y `SENSOR` (`TQ-01`, `CAM-01` o `VEH-01`).
3. Ejecute `python manage.py escuchar_mqtt`, o importe `iot/nodered_flujo_lacteos.json` en Node-RED y defina `URL_APP` y `TOKEN_SENSORES`.

**Opción B: plataforma Vento (`smart-dairy-frio`)**
El sensor `CAM-01` tiene el **código externo** `smart-dairy-frio`, así que el aplicativo acepta lecturas con ese nombre de dispositivo. Hay dos caminos:
- **MQTT:** en `.env`, apunte `MQTT_HOST`, `MQTT_USUARIO`, `MQTT_CLAVE` y `MQTT_TOPICO` al broker y al tópico que publica su red de Vento, y ejecute `escuchar_mqtt`.
- **HTTP:** configure una acción o *webhook* en Vento que haga `POST /api/lecturas/` con el encabezado `Authorization: Token <token de sensores>`.

En ambos casos el aplicativo acepta `{"sensor":"CAM-01","t":4.2}` y también `{"device":"smart-dairy-frio","temperature":4.2,"humidity":80,"timestamp":...}`. Si Vento usa otros nombres de campo, agréguelos en `CLAVES_*` de `lacteos/api.py`. Registre los otros dispositivos de Vento en *Administración → Sensores → código externo*.

## 7. ERP Odoo y comercio digital
1. En Odoo active Compras, Inventario, Fabricación, Ventas y Sitio web/eCommerce.
2. Complete `ODOO_URL`, `ODOO_DB`, `ODOO_USUARIO` y `ODOO_CLAVE` en `.env`.
3. Ejecute `python manage.py sincronizar_odoo`. Este comando crea productos con su GTIN y socios, publica las compras de leche aceptadas e importa los pedidos confirmados (incluidos los de la tienda en línea).
4. Opcional: el flujo `integraciones/n8n_pedidos_odoo.json` recibe pedidos por *webhook* en tiempo real.

## 8. Agente con gobernanza (F9)
- **Herramientas:** dos de lectura (inventario FEFO, pedidos pendientes) y una de escritura acotada (crear una propuesta **pendiente**).
- **Guardas** (`agente.validar`): bloquean lotes no liberados, vencidos, con vida menor a la que exige el cliente, cantidades mayores al stock o a lo pedido. Cada bloqueo se registra (KPI de E3).
- **Aprobación:** solo usuarios con el permiso *Can change propuesta del agente* (`responsable`).
- **Auditoría:** cada acción queda en *Auditoría*.
- **LLM opcional:** con `ANTHROPIC_API_KEY`, el LLM elige los lotes y redacta la justificación, pero sus propuestas pasan por las mismas guardas. `agente_mcp/servidor_mcp.py` expone las herramientas por MCP con el token `agente-mcp`.

## 9. Pruebas
```powershell
python -m unittest lacteos.nucleo.test_nucleo -v    # núcleo de cálculo (12 pruebas)
python manage.py test lacteos -v 2                  # funcionales e integración (web, API, agente, chatbot)
```
Para la prueba integral de extremo a extremo, siga `docs/protocolo_validacion_usuarios.md` (sección 4).

## 10. Datos de demostración frente a datos reales
`cargar_demo` genera **datos sintéticos** para probar las pantallas: 6 semanas, con las 3 primeras en FIFO por operador y las 3 últimas con el agente. **No son resultados.** Para el informe:
- borre la demo (`cargar_demo --limpiar` y luego elimine desde la Administración, o use una base nueva);
- registre datos reales durante al menos 4 semanas;
- haga los simulacros E1 y el SUS con el personal de la planta.

La demo no crea simulacros ni encuestas SUS a propósito.

## 11. Publicar con enlace (rúbrica: «aplicativo web funcional en link»)
Vea `docs/despliegue.md` (PythonAnywhere gratuito, paso a paso). La voz y la cámara para el QR requieren **HTTPS**, y PythonAnywhere ya lo trae.


## Publicación en GitHub

Consulta [PUBLICAR_EN_GITHUB.md](PUBLICAR_EN_GITHUB.md) para crear el repositorio y subir el proyecto. GitHub muestra el código; para usar la aplicación desde Internet hace falta desplegar Django en un servicio de alojamiento.
