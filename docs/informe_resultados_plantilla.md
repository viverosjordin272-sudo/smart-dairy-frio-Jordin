# Informe de resultados · Proyecto 1: Digitalización de la cadena de suministro láctea

> Plantilla para completar con **datos reales**. Los valores entre corchetes se miden o calculan; no use los datos de demostración.

## 1. Datos recogidos
- Periodo: [fecha inicio – fecha fin] (≥ 4 semanas con la solución en uso, además de la línea base).
- Volumen: [n] entregas, [n] ordeños, [n] lotes, [n] lecturas de sensores, [n] despachos.
- Limpieza: [n] duplicados, [n] valores imposibles, completitud de sensores [ %] (salida de `analisis_experimentos.py`).

## 2. Línea base frente a solución (tabla 1.5)

| Indicador | Línea base | Con la solución | Variación | Evidencia |
|---|---|---|---|---|
| Minutos de rastreo · % lotes con origen completo (E1) | [ ] | [ ] | [ ] | Simulacro con lotes al azar · Welch p = [ ] |
| Merma (%) · unidades vencidas · días de vida al cliente (E2) | [ ] | [ ] | [ ] | Periodos comparables / simulación · Mann-Whitney p = [ ] |
| Propuestas correctas · tiempo · acciones bloqueadas (E3) | [ ] | [ ] | [ ] | Revisión del responsable |
| Tiempo de recepción (min) · % rechazo | [ ] | [ ] | [ ] | Registro de entregas |
| Exactitud de inventario (%) | [ ] | [ ] | [ ] | Conteos físicos |
| Entregas a tiempo (%) · costo por entrega · kg CO₂ | [ ] | [ ] | [ ] | Despachos con GPS |

## 3. Pruebas funcionales y de integración
- `manage.py test lacteos`: [n] pruebas superadas (adjunte captura).
- Integración aplicativo ↔ Odoo ↔ sensores ↔ tablero ↔ agente: [resultado de cada enlace].

## 4. Capa físico-digital
- Disponibilidad de sensores: [ %]; latencia media [s]; excursiones detectadas: [n] (adjunte gráfico de *Sensores*).

## 5. Modelo de vida útil
- Ensayos: [n]. MAE con datos de prueba: ML [d] frente a cinético [d]. Efecto en la decisión: [ ].

## 6. Agente y usabilidad
- E3: [ %] correctas, [n] acciones bloqueadas, tiempo agente [s] frente a operador [min].
- SUS: media [ ], DE [ ], n = [ ] → [interpretación].

## 7. Prueba integral
- Pasos superados [n/14], tiempo total [min], errores manejados [lista], enlace al video.

## 8. Análisis integral de la cadena
- Lead time proveedor → cliente: [h]; costo logístico total: [$]; nivel de servicio: [ %].
- Eslabón cuello de botella: [ ] y mejora atribuible a la solución en cada eslabón: [ ].

## Figuras sugeridas
Mapa de la cadena (QGIS) · historia térmica de un lote · FIFO frente a FEFO dinámico · tablero Power BI · capturas del agente y de su aprobación · foto del prototipo ESP32 · usuarios en la prueba *in situ*.
