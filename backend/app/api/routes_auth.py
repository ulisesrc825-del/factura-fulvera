"""Autenticación interna: contraseña Argon2id → (MFA TOTP) → access JWT + refresh en cookie httpOnly."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_db
from ..models import User
from ..security import auth as sec
from ..services import audit
from ..services.serializers import user_out
from .deps import client_ip, current_user, login_limiter
from .schemas import ChangePasswordIn, LoginIn, MfaIn

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_COOKIE = "fv_refresh"


def _set_refresh(resp: Response, user: User) -> None:
    resp.set_cookie(REFRESH_COOKIE, sec.create_refresh_token(user), httponly=True, secure=settings.COOKIE_SECURE,
                    samesite="strict", max_age=settings.JWT_REFRESH_HOURS * 3600, path=f"{settings.API_PREFIX}/auth")


def _session(resp: Response, user: User) -> dict:
    _set_refresh(resp, user)
    return {"access_token": sec.create_access_token(user), "token_type": "bearer",
            "expires_in": settings.JWT_ACCESS_MINUTES * 60, "user": user_out(user)}


@router.post("/token", dependencies=[Depends(login_limiter)])
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    ip = client_ip(request)
    user = (await db.execute(select(User).where(func.lower(User.email) == body.email.lower()))).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if user and user.locked_until and user.locked_until > now:
        raise HTTPException(423, f"Cuenta bloqueada temporalmente. Intenta después de las {user.locked_until:%H:%M} UTC.")
    if not user or not user.is_active or not sec.verify_password(body.password, user.password_hash):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= settings.LOGIN_MAX_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
                user.failed_logins = 0
            await audit.record(db, "LOGIN_FAILED", user=user, ip=ip, entity_type="user", entity_id=user.id)
            await db.commit()
        raise HTTPException(401, "Correo o contraseña incorrectos")
    user.failed_logins = 0
    if sec.needs_rehash(user.password_hash):
        user.password_hash = sec.hash_password(body.password)
    await db.commit()

    if user.totp_enabled:
        return {"mfa_required": True, "mfa_token": sec.create_mfa_token(user, "mfa")}
    if user.role == "admin":
        # MFA obligatorio para admin: enrolamiento en el primer acceso
        secret = sec.new_totp_secret()
        user.totp_secret_enc = sec.encrypt_totp(secret)
        await db.commit()
        return {"mfa_setup_required": True, "mfa_token": sec.create_mfa_token(user, "mfa_setup"),
                "otpauth_uri": sec.totp_uri(secret, user.email, settings.APP_NAME), "secret": secret}
    user.last_login_at = now
    await audit.record(db, "LOGIN", user=user, ip=ip, entity_type="user", entity_id=user.id)
    await db.commit()
    return _session(response, user)


async def _mfa_user(db, token: str, purpose: str) -> User:
    try:
        data = sec.decode_token(token, purpose)
    except jwt.InvalidTokenError:
        raise HTTPException(401, "El paso de verificación expiró. Inicia sesión de nuevo.")
    user = await db.get(User, int(data["sub"]))
    if not user or not user.is_active or user.token_version != data.get("tv"):
        raise HTTPException(401, "Sesión inválida")
    return user


@router.post("/mfa/verify", dependencies=[Depends(login_limiter)])
async def mfa_verify(body: MfaIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    user = await _mfa_user(db, body.mfa_token, "mfa")
    if not user.totp_secret_enc or not sec.verify_totp(sec.decrypt_totp(user.totp_secret_enc), body.code):
        await audit.record(db, "MFA_FAILED", user=user, ip=client_ip(request), entity_type="user", entity_id=user.id)
        await db.commit()
        raise HTTPException(401, "Código de verificación incorrecto")
    user.last_login_at = datetime.now(timezone.utc)
    await audit.record(db, "LOGIN", user=user, ip=client_ip(request), entity_type="user", entity_id=user.id,
                       payload={"mfa": True})
    await db.commit()
    return _session(response, user)


@router.post("/mfa/enroll", dependencies=[Depends(login_limiter)])
async def mfa_enroll(body: MfaIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    user = await _mfa_user(db, body.mfa_token, "mfa_setup")
    if not user.totp_secret_enc or not sec.verify_totp(sec.decrypt_totp(user.totp_secret_enc), body.code):
        raise HTTPException(401, "Código incorrecto. Verifica la hora de tu teléfono y vuelve a intentar.")
    user.totp_enabled = True
    user.last_login_at = datetime.now(timezone.utc)
    await audit.record(db, "MFA_ENROLLED", user=user, ip=client_ip(request), entity_type="user", entity_id=user.id)
    await db.commit()
    return _session(response, user)


@router.post("/refresh")
async def refresh(request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise HTTPException(401, "Sin sesión")
    try:
        data = sec.decode_token(token, "refresh")
    except jwt.InvalidTokenError:
        response.delete_cookie(REFRESH_COOKIE, path=f"{settings.API_PREFIX}/auth")
        raise HTTPException(401, "Sesión expirada")
    user = await db.get(User, int(data["sub"]))
    if not user or not user.is_active or user.token_version != data.get("tv"):
        raise HTTPException(401, "Sesión revocada")
    return _session(response, user)


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(REFRESH_COOKIE, path=f"{settings.API_PREFIX}/auth")
    return {"ok": True}


@router.post("/logout-all")
async def logout_all(response: Response, user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    user.token_version += 1
    await db.commit()
    response.delete_cookie(REFRESH_COOKIE, path=f"{settings.API_PREFIX}/auth")
    return {"ok": True}


@router.get("/me")
async def me(user: User = Depends(current_user)):
    return user_out(user)


@router.post("/change-password")
async def change_password(body: ChangePasswordIn, request: Request, response: Response,
                          user: User = Depends(current_user), db: AsyncSession = Depends(get_db)):
    if not sec.verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "La contraseña actual no es correcta")
    errs = sec.password_policy_errors(body.new_password)
    if errs:
        raise HTTPException(422, "; ".join(errs))
    user.password_hash = sec.hash_password(body.new_password)
    user.must_change_password = False
    user.token_version += 1
    await audit.record(db, "PASSWORD_CHANGED", user=user, ip=client_ip(request), entity_type="user", entity_id=user.id)
    await db.commit()
    return _session(response, user)
