"""Hash Argon2id, JWT HMAC-SHA256 de vida corta y TOTP (MFA)."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from ..config import settings
from .crypto import decrypt, encrypt

_ph = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2)  # Argon2id
ALG = "HS256"
ISSUER = "fulvera-cfdi"


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerifyMismatchError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    return _ph.check_needs_rehash(hashed)


def password_policy_errors(pw: str) -> list[str]:
    errs = []
    if len(pw) < 10:
        errs.append("Mínimo 10 caracteres")
    if not any(c.isdigit() for c in pw):
        errs.append("Incluye al menos un número")
    if not any(c.isalpha() for c in pw):
        errs.append("Incluye al menos una letra")
    return errs


def _encode(claims: dict, ttl: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload = {**claims, "iat": now, "exp": now + ttl, "iss": ISSUER, "jti": secrets.token_hex(8)}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=ALG)


def create_access_token(user) -> str:
    return _encode(
        {"sub": str(user.id), "role": user.role, "tv": user.token_version, "typ": "access"},
        timedelta(minutes=settings.JWT_ACCESS_MINUTES),
    )


def create_refresh_token(user) -> str:
    return _encode(
        {"sub": str(user.id), "tv": user.token_version, "typ": "refresh"},
        timedelta(hours=settings.JWT_REFRESH_HOURS),
    )


def create_mfa_token(user, purpose: str) -> str:
    """Token intermedio (5 min) entre contraseña correcta y código TOTP."""
    return _encode({"sub": str(user.id), "typ": purpose, "tv": user.token_version}, timedelta(minutes=5))


def decode_token(token: str, expected_type: str) -> dict:
    data = jwt.decode(token, settings.JWT_SECRET, algorithms=[ALG], issuer=ISSUER)
    if data.get("typ") != expected_type:
        raise jwt.InvalidTokenError("Tipo de token inválido")
    return data


# ---------------- TOTP ----------------
def new_totp_secret() -> str:
    return pyotp.random_base32()


def encrypt_totp(secret: str) -> bytes:
    return encrypt(secret.encode(), "totp")


def decrypt_totp(blob: bytes) -> str:
    return decrypt(blob, "totp").decode()


def totp_uri(secret: str, email: str, issuer: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)


def verify_totp(secret: str, code: str) -> bool:
    code = (code or "").strip().replace(" ", "")
    return code.isdigit() and pyotp.TOTP(secret).verify(code, valid_window=1)
