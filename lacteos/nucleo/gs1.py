"""Utilidades GS1: dígito de control, cadena de elementos y GS1 Digital Link."""
from __future__ import annotations

from datetime import date, datetime


def digito_control(numero_sin_dc: str) -> int:
    """Dígito de control GS1 (módulo 10) para GTIN-8/12/13/14 o SSCC."""
    if not numero_sin_dc.isdigit():
        raise ValueError("El número debe contener solo dígitos")
    total = 0
    for i, c in enumerate(reversed(numero_sin_dc)):
        total += int(c) * (3 if i % 2 == 0 else 1)
    return (10 - total % 10) % 10


def gtin_valido(gtin: str) -> bool:
    return gtin.isdigit() and len(gtin) in (8, 12, 13, 14) and digito_control(gtin[:-1]) == int(gtin[-1])


def gtin14(gtin: str) -> str:
    """Normaliza un GTIN a 14 dígitos (rellena con ceros a la izquierda)."""
    return gtin.zfill(14)


def completar_gtin(base_sin_dc: str) -> str:
    return base_sin_dc + str(digito_control(base_sin_dc))


def _yymmdd(f: date | datetime) -> str:
    return f.strftime("%y%m%d")


def cadena_elementos(gtin: str, lote: str, vencimiento: date | datetime | None = None,
                     elaboracion: date | datetime | None = None) -> str:
    """Cadena legible GS1: (01) GTIN (11) elaboración (17) vencimiento (10) lote."""
    partes = [f"(01){gtin14(gtin)}"]
    if elaboracion:
        partes.append(f"(11){_yymmdd(elaboracion)}")
    if vencimiento:
        partes.append(f"(17){_yymmdd(vencimiento)}")
    partes.append(f"(10){lote}")  # el lote (longitud variable) va al final
    return "".join(partes)


def digital_link(dominio: str, gtin: str, lote: str, vencimiento: date | datetime | None = None) -> str:
    """URL GS1 Digital Link que se codifica en el QR del producto."""
    url = f"{dominio.rstrip('/')}/01/{gtin14(gtin)}/10/{lote}"
    if vencimiento:
        url += f"?17={_yymmdd(vencimiento)}"
    return url


def sscc(prefijo_empresa: str, referencia_serial: int, extension: int = 0) -> str:
    """SSCC de 18 dígitos para identificar pallets o canastas despachadas al CEDI."""
    cuerpo = f"{extension}{prefijo_empresa}"
    serial = str(referencia_serial).zfill(16 - len(prefijo_empresa))
    base = (cuerpo + serial)[:17]
    return base + str(digito_control(base))
