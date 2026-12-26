"""Usuarios internos, perfil fiscal único (company_profile) y CSD."""
from __future__ import annotations

from datetime import datetime, timezone

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..fiscal import catalogs as cat
from ..fiscal.cfdi_xml import certificate_number, certificate_rfc, load_certificate, load_private_key
from ..fiscal.rfc import normalize_rfc, person_type, validate_rfc
from ..models import CompanyProfile, User
from ..security import auth as sec
from ..security.crypto import encrypt
from ..services import audit
from ..services.invoices import get_company
from ..services.serializers import company_out, user_out
from .deps import ADMIN, READERS, client_ip, require
from .schemas import CompanyIn, UserCreate, UserUpdate

router = APIRouter(tags=["administración"])


# ------------------------------------------------------------------ Usuarios
@router.get("/users")
async def list_users(_: User = Depends(require(*ADMIN)), db: AsyncSession = Depends(get_db)):
    return [user_out(u) for u in (await db.execute(select(User).order_by(User.id))).scalars()]


@router.post("/users", status_code=201)
async def create_user(body: UserCreate, request: Request, admin: User = Depends(require(*ADMIN)),
                      db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(User).where(func.lower(User.email) == body.email.lower()))).scalar_one_or_none():
        raise HTTPException(409, "Ya existe un usuario con ese correo")
    errs = sec.password_policy_errors(body.password)
    if errs:
        raise HTTPException(422, "; ".join(errs))
    u = User(email=body.email.lower(), full_name=body.full_name, role=body.role,
             password_hash=sec.hash_password(body.password), must_change_password=True)
    db.add(u)
    await db.flush()
    await audit.record(db, "USER_CREATED", user=admin, ip=client_ip(request), entity_type="user", entity_id=u.id,
                       payload={"email": u.email, "role": u.role})
    await db.commit()
    return user_out(u)


@router.patch("/users/{user_id}")
async def update_user(user_id: int, body: UserUpdate, request: Request, admin: User = Depends(require(*ADMIN)),
                      db: AsyncSession = Depends(get_db)):
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Usuario no encontrado")
    if u.id == admin.id and (body.role not in (None, "admin") or body.is_active is False):
        raise HTTPException(400, "No puedes quitarte el rol de administrador ni desactivarte")
    changes = body.model_dump(exclude_unset=True, exclude={"password"})
    for k, v in changes.items():
        setattr(u, k, v)
    if body.password:
        errs = sec.password_policy_errors(body.password)
        if errs:
            raise HTTPException(422, "; ".join(errs))
        u.password_hash = sec.hash_password(body.password)
        u.must_change_password = True
        changes["password"] = "***"
    if changes:
        u.token_version += 1  # revoca sesiones activas
    await audit.record(db, "USER_UPDATED", user=admin, ip=client_ip(request), entity_type="user", entity_id=u.id,
                       payload=changes)
    await db.commit()
    return user_out(u)


@router.post("/users/{user_id}/reset-mfa")
async def reset_mfa(user_id: int, request: Request, admin: User = Depends(require(*ADMIN)),
                    db: AsyncSession = Depends(get_db)):
    u = await db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Usuario no encontrado")
    u.totp_enabled, u.totp_secret_enc = False, None
    u.token_version += 1
    await audit.record(db, "MFA_RESET", user=admin, ip=client_ip(request), entity_type="user", entity_id=u.id)
    await db.commit()
    return user_out(u)


# ------------------------------------------------------------------ Perfil fiscal
@router.get("/company")
async def get_company_profile(_: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db)):
    c = await get_company(db)
    return {"setup_required": c is None or not c.csd_cer_enc, "company": company_out(c)}


@router.put("/company")
async def upsert_company(body: CompanyIn, request: Request, admin: User = Depends(require(*ADMIN)),
                         db: AsyncSession = Depends(get_db)):
    rfc = normalize_rfc(body.rfc)
    if err := validate_rfc(rfc):
        raise HTTPException(422, err)
    reg = cat.REGIMENES.get(body.tax_regime)
    ptype = person_type(rfc)
    if not reg or not (reg[1] if ptype == "fisica" else reg[2]):
        raise HTTPException(422, "Régimen fiscal inválido para el tipo de persona del RFC")
    c = await get_company(db)
    if c and c.csd_cer_enc and c.rfc != rfc:
        raise HTTPException(409, "El RFC no puede cambiar mientras exista un CSD cargado de otro RFC")
    created = c is None
    if created:
        c = CompanyProfile(id=1)
        db.add(c)
    data = body.model_dump()
    data["rfc"] = rfc
    data["legal_name"] = " ".join(body.legal_name.upper().split())
    for k, v in data.items():
        setattr(c, k, v)
    await audit.record(db, "COMPANY_CREATED" if created else "COMPANY_UPDATED", user=admin, ip=client_ip(request),
                       entity_type="company_profile", entity_id=1, payload=data)
    await db.commit()
    return company_out(c)


@router.post("/company/csd")
async def upload_csd(request: Request, cer: UploadFile = File(...), key: UploadFile = File(...),
                     password: str = Form(...), admin: User = Depends(require(*ADMIN)),
                     db: AsyncSession = Depends(get_db)):
    c = await get_company(db)
    if not c:
        raise HTTPException(409, "Primero registra los datos fiscales de la empresa")
    cer_bytes, key_bytes = await cer.read(), await key.read()
    if len(cer_bytes) > 20_000 or len(key_bytes) > 20_000:
        raise HTTPException(413, "Archivos demasiado grandes para un CSD")
    try:
        cert = load_certificate(cer_bytes)
    except Exception:
        raise HTTPException(422, "El archivo .cer no es un certificado válido (formato DER)")
    try:
        pkey = load_private_key(key_bytes, password.encode())
    except Exception:
        raise HTTPException(422, "No se pudo abrir la llave privada: verifica el archivo .key y la contraseña")
    if not isinstance(pkey, rsa.RSAPrivateKey) or pkey.public_key().public_numbers() != cert.public_key().public_numbers():
        raise HTTPException(422, "La llave privada no corresponde al certificado")
    cert_rfc = certificate_rfc(cert)
    if cert_rfc and cert_rfc.upper() != c.rfc:
        raise HTTPException(422, f"El certificado pertenece al RFC {cert_rfc}, no a {c.rfc}")
    now = datetime.now(timezone.utc)
    if cert.not_valid_after_utc < now:
        raise HTTPException(422, "El certificado está vencido")
    ou = [a for a in cert.subject if a.oid.dotted_string == "2.5.4.11"]
    warnings = []
    if not ou:
        warnings.append("El certificado no tiene unidad organizacional (OU): verifica que sea un CSD y no tu e.firma.")
    c.csd_cer_enc = encrypt(cer_bytes, "csd:cer")
    c.csd_key_enc = encrypt(key_bytes, "csd:key")
    c.csd_password_enc = encrypt(password.encode(), "csd:password")
    c.csd_serial = certificate_number(cert)
    c.csd_valid_from = cert.not_valid_before_utc
    c.csd_valid_to = cert.not_valid_after_utc
    c.csd_uploaded_at = now
    del pkey, key_bytes, password
    await audit.record(db, "UPDATE_CSD", user=admin, ip=client_ip(request), entity_type="company_profile", entity_id=1,
                       payload={"serial": c.csd_serial, "valid_to": c.csd_valid_to.isoformat(), "rfc": cert_rfc})
    await db.commit()
    return {"company": company_out(c), "warnings": warnings}


@router.get("/catalogs")
async def catalogs():
    return cat.catalog_payload()
