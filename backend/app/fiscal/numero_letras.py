"""Importe con letra (español MX): 1234.5 → 'MIL DOSCIENTOS TREINTA Y CUATRO PESOS 50/100 M.N.'"""
from __future__ import annotations

from decimal import Decimal

from .calculator import q2

_U = ["", "UNO", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE", "DIEZ", "ONCE", "DOCE",
      "TRECE", "CATORCE", "QUINCE", "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE", "VEINTE", "VEINTIUNO",
      "VEINTIDÓS", "VEINTITRÉS", "VEINTICUATRO", "VEINTICINCO", "VEINTISÉIS", "VEINTISIETE", "VEINTIOCHO",
      "VEINTINUEVE"]
_D = ["", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA"]
_C = ["", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS", "SEISCIENTOS", "SETECIENTOS",
      "OCHOCIENTOS", "NOVECIENTOS"]


def _hasta_999(n: int) -> str:
    if n == 0:
        return ""
    if n == 100:
        return "CIEN"
    c, r = divmod(n, 100)
    parts = [_C[c]] if c else []
    if r < 30:
        parts.append(_U[r])
    else:
        d, u = divmod(r, 10)
        parts.append(_D[d] + (f" Y {_U[u]}" if u else ""))
    return " ".join(p for p in parts if p)


def entero_a_letras(n: int) -> str:
    if n == 0:
        return "CERO"
    millones, resto = divmod(n, 1_000_000)
    miles, unidades = divmod(resto, 1000)
    out = []
    if millones:
        out.append("UN MILLÓN" if millones == 1 else f"{entero_a_letras(millones)} MILLONES")
    if miles:
        out.append("MIL" if miles == 1 else f"{_hasta_999(miles)} MIL")
    if unidades:
        out.append(_hasta_999(unidades))
    text = " ".join(out)
    for unit in ("MIL", "MILLONES"):
        text = text.replace(f"VEINTIUNO {unit}", f"VEINTIÚN {unit}").replace(f"UNO {unit}", f"UN {unit}")
    return text


def importe_con_letra(total: Decimal, moneda: str = "MXN") -> str:
    total = q2(total)
    entero = int(total)
    cent = int((total - entero) * 100)
    palabras = entero_a_letras(entero)
    if palabras.endswith("UNO"):
        palabras = palabras[:-1]
    if moneda == "MXN":
        nombre = "PESO" if entero == 1 else "PESOS"
        if palabras.endswith("MILLÓN") or palabras.endswith("MILLONES"):
            nombre = "DE " + nombre
        return f"{palabras} {nombre} {cent:02d}/100 M.N."
    return f"{palabras} {cent:02d}/100 {moneda}"
