# Guion de la exposición de resultados (1 de diciembre de 2026) · 12–15 min

1. **Problema y línea base** (1,5 min): registros en papel, despacho por orden de llegada, merma sin cuantificar.
2. **Solución y arquitectura** (2 min): diagrama del README; eje de innovación, la vida útil dinámica.
3. **Demo en vivo** (5 min), sobre el enlace público:
   - Voz: «temperatura de la cámara» → respuesta hablada.
   - Forzar una excursión (`simular_sensores --excursion CAM-01`) → alerta → baja la vida restante del lote → cambia el orden en *Inventario FEFO dinámico*.
   - Pedido → el agente propone (mostrar una acción bloqueada) → el responsable aprueba → despacho con contrato JSON al CEDI.
   - El público escanea el QR de una etiqueta con su celular → página de procedencia.
4. **Prototipo físico** (1 min): ESP32 + DS18B20, foto o en vivo.
5. **Resultados** (3 min): tabla antes/después, E1–E3, SUS y prueba integral (video de 60 s).
6. **Discusión y trabajos futuros** (1 min): costo de los sensores frente al ahorro en merma, adopción por el personal, limitaciones y gemelo digital.
7. Preguntas.

Plan B si falla Internet: correr en local con `runserver` y tener el video de la prueba integral.
