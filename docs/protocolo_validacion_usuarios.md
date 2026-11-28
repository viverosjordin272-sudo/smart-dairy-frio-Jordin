# Protocolo de validación con usuarios *in situ* (rúbrica: 3 puntos)

**Objetivo:** demostrar con evidencia en la planta que el aplicativo funciona y que el personal lo puede usar. Cada prueba deja datos en el aplicativo y evidencia (fotos o video).

## 1. Participantes y consentimiento
- 5 a 8 usuarios reales: operario de acopio, operario de producción, bodeguero o encargado de cámara, responsable de planta y, si es posible, un cliente (tienda o comedor).
- Antes de empezar, lea el consentimiento: *«Participo voluntariamente en la prueba del aplicativo Smart Dairy Frío. Se registrará el tiempo de las tareas y mis respuestas a un cuestionario anónimo. Autorizo / no autorizo fotos y video sin mostrar mi rostro.»* Registre la firma o la aceptación verbal.

## 2. Tareas de prueba (una hoja por participante)

| # | Tarea | Éxito si… | Registrar |
|---|---|---|---|
| T1 | Registrar el ordeño de una vaca escaneando su arete | Ordeño guardado | tiempo, errores, ayudas |
| T2 | Recibir una entrega con la *Recepción guiada* | Decisión registrada | tiempo de recepción |
| T3 | Crear un lote y imprimir su etiqueta QR | Etiqueta impresa | tiempo |
| T4 | Decir «temperatura de la cámara» con el botón de voz | Respuesta hablada correcta | ¿entendió a la primera? |
| T5 | Preguntar al chatbot «lotes en riesgo» | Lista correcta | — |
| T6 | Aprobar o rechazar una propuesta del agente (solo responsable) | Despacho creado o rechazo justificado | ¿la propuesta era correcta? (E3) |
| T7 | Escanear el QR de un producto con el celular | Página de procedencia abierta | — |
| T8 | Rastrear un lote al azar hasta su ordeño (E1) | Origen completo | minutos (cronómetro de la pantalla) |

Mida para cada tarea: **tasa de éxito**, **tiempo** y **número de ayudas**.

## 3. Experimentos

**E1 · Trazabilidad (papel frente a aplicativo).** Elija al azar 10 lotes (5 antiguos, todavía registrados en papel, y 5 en el aplicativo). Cronometre el rastreo hasta el ordeño de origen con cada método y regístrelo en *Trazabilidad → Registrar simulacro*. Indicadores: minutos y % de lotes con origen completo. La pantalla *Experimentos* calcula la prueba t de Welch.

**E2 · FIFO frente a FEFO frente a FEFO dinámico.** Con al menos 4 semanas de datos reales, abra *Experimentos*: la simulación usa sus lotes y pedidos reales. Repita con el error del modelo (MAE de `entrenar_vida_util`) para no sobreestimar el beneficio. Complemente con la merma real antes y después (`analitica/analisis_experimentos.py`, prueba de Mann-Whitney).

**E3 · Agente frente a operador.** Durante una semana, para cada pedido: el operador planifica el despacho a mano (registre los minutos en *Manual FIFO*) y el agente genera su propuesta. El responsable marca si la propuesta es correcta. Indicadores: % de propuestas correctas, tiempo de decisión y acciones riesgosas bloqueadas.

**SUS.** Al final, cada participante responde el cuestionario en *Experimentos → Cuestionario SUS* (10 ítems, escala 1–5). Una media de 68 o más se interpreta como usabilidad aceptable.

## 4. Prueba integral de extremo a extremo (obligatoria, en video)
Un caso real recorre todas las capas. Marque cada paso y anote la hora:

- [ ] Ordeño registrado (arete) → [ ] entrega por *Recepción guiada* con lectura del sensor del tanque
- [ ] Lote creado con QR → [ ] lecturas de la cámara (ESP32 o Vento) asociadas al lote → [ ] vida restante calculada
- [ ] Producto sincronizado con Odoo → [ ] pedido desde la tienda en línea (Odoo eCommerce o API)
- [ ] Tablero o Power BI actualizado → [ ] agente propone el despacho → [ ] responsable aprueba
- [ ] Despacho con GPS y temperatura en tránsito → [ ] contrato JSON enviado al CEDI
- [ ] Cliente escanea el QR → [ ] alerta de n8n recibida por correo

**Casos de error que deben mostrarse:** sensor desconectado (alerta «sensor sin datos»), API del CEDI caída (queda «error» y se reenvía), dato inválido (temperatura 150 °C rechazada) y acción rechazada (token de sensores intentando proponer un despacho → 403; operador intentando aprobar → sin permiso).

## 5. Evidencias para la carpeta comprimida
```
Entrega_Grupo1_SmartDairyFrio/
├── 01_aplicativo/            lacteos_upec.zip + enlace público + usuarios de prueba
├── 02_prototipo_fisico/      fotos del ESP32 instalado, esquema de conexión, video del sensor
├── 03_validacion_usuarios/   consentimientos, hojas de tareas, export SUS (sus.csv), simulacros (simulacros.csv)
├── 04_videos/                prueba integral, demo de voz y chatbot, escaneo de QR
├── 05_fotografias/           planta, usuarios probando (sin rostros si no autorizaron)
├── 06_analitica/             CSV exportados, tablero Power BI (.pbix), salidas de analisis_experimentos.py
└── 07_informe/               informe de resultados (Word/PDF) y presentación
```
