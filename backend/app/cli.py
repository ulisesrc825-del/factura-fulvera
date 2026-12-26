"""Herramientas de administración.

    python -m app.cli init-db                      Aplica migraciones (Alembic) + triggers
    python -m app.cli create-admin EMAIL NOMBRE    Crea el primer administrador (pide contraseña)
    python -m app.cli seed-demo                    Datos de demostración + CSD de PRUEBA (solo desarrollo)
    python -m app.cli totp EMAIL                   Muestra el código TOTP vigente (solo desarrollo)
    python -m app.cli load-postal-codes ARCHIVO    Carga c_CodigoPostal (CSV: codigo,estado)
"""
from __future__ import annotations

import asyncio
import csv
import getpass
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from .config import BASE_DIR, settings


def init_db() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BASE_DIR / "alembic"))
    command.upgrade(cfg, "head")
    print("✔ Base de datos migrada")


async def _create_admin(email: str, name: str, password: str, role: str = "admin") -> None:
    from sqlalchemy import select

    from .db import SessionLocal
    from .models import User
    from .security.auth import hash_password, password_policy_errors

    errs = password_policy_errors(password)
    if errs:
        raise SystemExit("Contraseña débil: " + "; ".join(errs))
    async with SessionLocal() as db:
        if (await db.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none():
            raise SystemExit("Ya existe ese usuario")
        db.add(User(email=email.lower(), full_name=name, role=role, password_hash=hash_password(password)))
        await db.commit()
    print(f"✔ Usuario {role} creado: {email}")


def make_test_csd(rfc: str, name: str, password: bytes) -> tuple[bytes, bytes]:
    """Certificado autofirmado SOLO PARA PRUEBAS (el PAC sandbox local lo acepta; un PAC real no)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID, ObjectIdentifier

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, name),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, name),
        x509.NameAttribute(NameOID.COUNTRY_NAME, "MX"),
        x509.NameAttribute(ObjectIdentifier("2.5.4.45"), f"{rfc} / XAXX010101000"),
        x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, "Pruebas Sandbox"),
    ])
    serial = int.from_bytes(b"30001000000500003416", "big")
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
            .serial_number(serial).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=4 * 365))
            .add_extension(x509.KeyUsage(True, True, False, False, False, False, False, False, False), critical=True)
            .sign(key, hashes.SHA256()))
    cer = cert.public_bytes(serialization.Encoding.DER)
    der_key = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                serialization.BestAvailableEncryption(password))
    return cer, der_key


async def _seed_demo() -> None:
    from sqlalchemy import func, select

    from .db import SessionLocal
    from .fiscal.cfdi_xml import certificate_number, load_certificate
    from .models import CompanyProfile, Customer, Product, User
    from .security.auth import encrypt_totp, hash_password
    from .security.crypto import encrypt

    if settings.ENV == "production":
        raise SystemExit("seed-demo está deshabilitado en producción")
    async with SessionLocal() as db:
        if (await db.execute(select(func.count()).select_from(User))).scalar():
            print("La base ya tiene usuarios; seed-demo no hace nada.")
            return
        totp_secret = "JBSWY3DPEHPK3PXPFULVERA2DEMO2345"
        users = [
            User(email="admin@fulvera.mx", full_name="Administración Fulvera", role="admin",
                 password_hash=hash_password("Fulvera2025!"), totp_enabled=True, totp_secret_enc=encrypt_totp(totp_secret)),
            User(email="operativo@fulvera.mx", full_name="Mostrador Fulvera", role="operativo",
                 password_hash=hash_password("Operativo2025!")),
            User(email="contador@fulvera.mx", full_name="Despacho Contable", role="contador",
                 password_hash=hash_password("Contador2025!")),
        ]
        db.add_all(users)
        rfc, name = "EKU9003173C9", "ESCUELA KEMPER URGATE"
        pwd = b"12345678a"
        cer, key = make_test_csd(rfc, name, pwd)
        cert = load_certificate(cer)
        db.add(CompanyProfile(
            id=1, rfc=rfc, legal_name=name, trade_name="Fulvera", tax_regime="601", zip_code="42501",
            email="facturacion@fulvera.mx", phone="55 1234 5678", address="Av. Reforma 100, Pachuca, Hgo.",
            csd_cer_enc=encrypt(cer, "csd:cer"), csd_key_enc=encrypt(key, "csd:key"),
            csd_password_enc=encrypt(pwd, "csd:password"), csd_serial=certificate_number(cert),
            csd_valid_from=cert.not_valid_before_utc, csd_valid_to=cert.not_valid_after_utc,
            csd_uploaded_at=datetime.now(timezone.utc)))
        db.add_all([
            Product(sku="SRV-CONS", description="Consultoría en facturación electrónica (hora)", sat_product_code="80101500",
                    sat_unit_code="HUR", unit_name="Hora", unit_price=Decimal("950.00"), iva_rate="0.160000"),
            Product(sku="SRV-SOP", description="Soporte técnico mensual", sat_product_code="81112200",
                    sat_unit_code="E48", unit_name="Servicio", unit_price=Decimal("2500.00"), iva_rate="0.160000"),
            Product(sku="CAF-001", description="Café de especialidad 250 g", sat_product_code="50201700",
                    sat_unit_code="H87", unit_name="Pieza", unit_price=Decimal("185.00"), iva_rate="0.000000"),
            Product(sku="LIB-001", description="Libro: Guía práctica CFDI 4.0", sat_product_code="55101500",
                    sat_unit_code="H87", unit_name="Pieza", unit_price=Decimal("320.00"), iva_rate="EXENTO"),
            Product(sku="BEB-001", description="Bebida saborizada 600 ml", sat_product_code="50202300",
                    sat_unit_code="H87", unit_name="Pieza", unit_price=Decimal("22.00"), iva_rate="0.160000",
                    ieps_rate=Decimal("0.080000")),
        ])
        db.add_all([
            Customer(rfc="XIA190128J61", legal_name="XENON INDUSTRIAL ARTICLES", zip_code="76343", tax_regime="601",
                     cfdi_use="G03", email="compras@xenon.example"),
            Customer(rfc="MASO451221PM4", legal_name="MARIA OLIVIA MARTINEZ SAGAZ", zip_code="80290", tax_regime="612",
                     cfdi_use="G03", email="olivia@example.com"),
            Customer(rfc="XAXX010101000", legal_name="PUBLICO EN GENERAL", zip_code="42501", tax_regime="616",
                     cfdi_use="S01"),
        ])
        await db.commit()
    print("✔ Datos demo creados (CSD de PRUEBA autofirmado, solo funciona con PAC_PROVIDER=sandbox)")
    print("  admin@fulvera.mx     / Fulvera2025!   (MFA TOTP, secreto: %s)" % totp_secret)
    print("  operativo@fulvera.mx / Operativo2025!")
    print("  contador@fulvera.mx  / Contador2025!")
    print("  Código TOTP actual:  python -m app.cli totp admin@fulvera.mx")


async def _totp(email: str) -> None:
    import pyotp
    from sqlalchemy import select

    from .db import SessionLocal
    from .models import User
    from .security.auth import decrypt_totp

    if settings.ENV == "production":
        raise SystemExit("Deshabilitado en producción")
    async with SessionLocal() as db:
        u = (await db.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
        if not u or not u.totp_secret_enc:
            raise SystemExit("Usuario sin TOTP configurado")
        print(pyotp.TOTP(decrypt_totp(u.totp_secret_enc)).now())


async def _load_postal(path: str) -> None:
    from sqlalchemy import delete

    from .db import SessionLocal
    from .models import SatPostalCode

    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.reader(f):
            if r and r[0].strip().isdigit():
                rows.append({"code": r[0].strip().zfill(5), "state": (r[1].strip() if len(r) > 1 else None)})
    async with SessionLocal() as db:
        await db.execute(delete(SatPostalCode))
        for i in range(0, len(rows), 5000):
            db.add_all([SatPostalCode(**x) for x in rows[i:i + 5000]])
            await db.flush()
        await db.commit()
    print(f"✔ {len(rows)} códigos postales cargados")


def main(argv: list[str]) -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    if not argv:
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    if cmd == "init-db":
        init_db()
    elif cmd == "create-admin":
        if len(args) < 2:
            raise SystemExit("Uso: create-admin EMAIL 'NOMBRE COMPLETO'")
        pw = getpass.getpass("Contraseña (mín. 10, letras y números): ")
        asyncio.run(_create_admin(args[0], args[1], pw))
    elif cmd == "seed-demo":
        asyncio.run(_seed_demo())
    elif cmd == "totp":
        asyncio.run(_totp(args[0]))
    elif cmd == "load-postal-codes":
        asyncio.run(_load_postal(args[0]))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
