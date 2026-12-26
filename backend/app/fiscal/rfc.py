"""Validación sintáctica de RFC (expresión oficial SAT + fecha válida)."""
from __future__ import annotations

import re
from datetime import date

RFC_RE = re.compile(r"^([A-ZÑ&]{3,4})(\d{2})(\d{2})(\d{2})([A-Z\d]{2})([A\d])$")
GENERIC_NATIONAL = "XAXX010101000"
GENERIC_FOREIGN = "XEXX010101000"
GENERIC = {GENERIC_NATIONAL, GENERIC_FOREIGN}

# Palabras inconvenientes que el SAT sustituye (la última letra por X); aquí solo se detectan.
_SUFFIX_RE = re.compile(
    r"[\s,]+(S\.?\s?A\.?\s?P\.?\s?I\.?|S\.?\s?A\.?\s?B\.?|S\.?\s?A\.?|S\.?\s?C\.?|S\.?\s?DE\s?R\.?\s?L\.?|A\.?\s?C\.?)"
    r"(\s?DE\s?C\.?\s?V\.?)?\.?\s*$",
    re.IGNORECASE,
)


def normalize_rfc(rfc: str) -> str:
    return (rfc or "").strip().upper().replace(" ", "").replace("-", "")


def person_type(rfc: str) -> str | None:
    """'moral' (12), 'fisica' (13) o None si inválido."""
    rfc = normalize_rfc(rfc)
    if len(rfc) == 12:
        return "moral"
    if len(rfc) == 13:
        return "fisica"
    return None


def validate_rfc(rfc: str) -> str | None:
    """Devuelve mensaje de error o None si el RFC es sintácticamente válido."""
    rfc = normalize_rfc(rfc)
    if rfc in GENERIC:
        return None
    m = RFC_RE.match(rfc)
    if not m:
        return "El RFC no cumple el formato SAT (3-4 letras, fecha AAMMDD y homoclave de 3 caracteres)."
    letters = m.group(1)
    if len(rfc) == 12 and len(letters) != 3 or len(rfc) == 13 and len(letters) != 4:
        return "Longitud de RFC inconsistente con el tipo de persona."
    yy, mm, dd = int(m.group(2)), int(m.group(3)), int(m.group(4))
    for century in (2000, 1900):
        try:
            date(century + yy, mm, dd)
            return None
        except ValueError:
            continue
    return "La fecha contenida en el RFC no es válida."


def has_capital_regime_suffix(name: str) -> bool:
    """CFDI 4.0: el nombre del receptor va sin régimen societario (S.A. DE C.V., etc.)."""
    return bool(_SUFFIX_RE.search(name or ""))


def strip_capital_regime(name: str) -> str:
    return _SUFFIX_RE.sub("", name or "").strip()
