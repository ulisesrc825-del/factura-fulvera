"""Cifrado simétrico autenticado AES-256-GCM para el paquete CSD y secretos TOTP.

Formato del blob: nonce(12) ‖ ciphertext ‖ tag(16). Se usa AAD (datos asociados) por tipo de
secreto para que un blob no pueda reutilizarse en otro campo.
"""
from __future__ import annotations

import os
from contextlib import contextmanager

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..config import settings


def encrypt(plaintext: bytes, aad: str, key: bytes | None = None) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key or settings.master_key).encrypt(nonce, plaintext, aad.encode())


def decrypt(blob: bytes, aad: str, key: bytes | None = None) -> bytes:
    return AESGCM(key or settings.master_key).decrypt(blob[:12], blob[12:], aad.encode())


def wipe(buf: bytearray) -> None:
    """Sobrescribe un buffer mutable (mejor esfuerzo en Python)."""
    for i in range(len(buf)):
        buf[i] = 0


class CSDMaterial:
    """Material del CSD descifrado; vive solo dentro de `open_csd()`."""

    __slots__ = ("cer", "key", "password")

    def __init__(self, cer: bytearray, key: bytearray, password: bytearray):
        self.cer, self.key, self.password = cer, key, password


@contextmanager
def open_csd(company):
    """Descifra el CSD en memoria volátil y lo purga al salir del bloque."""
    if not (company and company.csd_cer_enc and company.csd_key_enc and company.csd_password_enc):
        raise RuntimeError("CSD no configurado")
    mat = CSDMaterial(
        bytearray(decrypt(company.csd_cer_enc, "csd:cer")),
        bytearray(decrypt(company.csd_key_enc, "csd:key")),
        bytearray(decrypt(company.csd_password_enc, "csd:password")),
    )
    try:
        yield mat
    finally:
        wipe(mat.cer)
        wipe(mat.key)
        wipe(mat.password)
