"""
Reglas de aceptación de leche cruda para el agente guiado de recepción.

Los umbrales son valores de referencia habituales para leche cruda en Ecuador
(NTE INEN 9). ANTES DE USARLOS, el grupo debe verificarlos contra la versión
vigente de la norma y las especificaciones de la planta, y ajustarlos aquí.
"""
from __future__ import annotations

UMBRALES = {
    "densidad": (1.028, 1.033, "g/mL"),
    "acidez_dornic": (13.0, 18.0, "°D"),
    "grasa_pct": (3.0, None, "%"),
    "proteina_pct": (2.9, None, "%"),
    "solidos_totales_pct": (11.2, None, "%"),
    "temperatura_llegada": (None, 10.0, "°C"),
    "ufc_ml": (None, 1.5e6, "UFC/mL"),
    "ccs_ml": (None, 7.0e5, "CCS/mL"),
}
CRITICOS = {"antibioticos", "prueba_alcohol_ok", "acidez_dornic", "densidad"}


def evaluar(datos: dict) -> dict:
    """Devuelve {"decision": "aceptar"|"rechazar"|"revisar", "hallazgos": [...]}"""
    hallazgos = []
    if datos.get("antibioticos"):
        hallazgos.append({"parametro": "antibioticos", "critico": True,
                          "mensaje": "Prueba de antibióticos POSITIVA: la leche no puede procesarse"})
    if datos.get("prueba_alcohol_ok") is False:
        hallazgos.append({"parametro": "prueba_alcohol_ok", "critico": True,
                          "mensaje": "Prueba de alcohol inestable (leche ácida o con problemas de estabilidad térmica)"})
    for clave, (minimo, maximo, unidad) in UMBRALES.items():
        v = datos.get(clave)
        if v in (None, ""):
            continue
        v = float(v)
        if minimo is not None and v < minimo:
            hallazgos.append({"parametro": clave, "critico": clave in CRITICOS,
                              "mensaje": f"{clave} = {v:g} {unidad} por debajo del mínimo {minimo:g}"})
        if maximo is not None and v > maximo:
            hallazgos.append({"parametro": clave, "critico": clave in CRITICOS,
                              "mensaje": f"{clave} = {v:g} {unidad} por encima del máximo {maximo:g}"})
    if any(h["critico"] for h in hallazgos):
        decision = "rechazar"
    elif hallazgos:
        decision = "revisar"
    else:
        decision = "aceptar"
    return {"decision": decision, "hallazgos": hallazgos}
