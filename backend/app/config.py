"""Configuración central (12-factor). Todo valor sensible llega por variables de entorno."""
from __future__ import annotations

import base64
import os
import secrets
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", extra="ignore")

    # --- General ---
    APP_NAME: str = "Fulvera Facturación"
    ENV: Literal["development", "test", "production"] = "development"
    TIMEZONE: str = "America/Mexico_City"
    API_PREFIX: str = "/api"
    PUBLIC_BASE_URL: str = "http://localhost:5173"  # URL del frontend (enlaces/QR)
    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # --- Base de datos ---
    DATABASE_URL: str = f"sqlite+aiosqlite:///{(BASE_DIR / 'fulvera.db').as_posix()}"

    # --- Seguridad ---
    JWT_SECRET: str = ""
    JWT_ACCESS_MINUTES: int = 20  # 15–30 min según documento
    JWT_REFRESH_HOURS: int = 10  # una jornada laboral
    MASTER_KEY_B64: str = ""  # 32 bytes en base64 (AES-256-GCM). Producción: KMS/Vault → env
    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_LOCK_MINUTES: int = 15
    COOKIE_SECURE: bool = False

    # --- Cola de timbrado ---
    QUEUE_MODE: Literal["inline", "celery"] = "inline"
    REDIS_URL: str = "redis://localhost:6379/0"

    # --- Almacenamiento ---
    STORAGE_BACKEND: Literal["local", "s3"] = "local"
    LOCAL_STORAGE_DIR: str = str(BASE_DIR / "storage")
    S3_ENDPOINT_URL: str | None = None
    S3_PUBLIC_ENDPOINT_URL: str | None = None  # host visible para el navegador (firma de URLs)
    S3_BUCKET: str = "fulvera-cfdi"
    S3_ACCESS_KEY: str | None = None
    S3_SECRET_KEY: str | None = None
    S3_REGION: str = "auto"
    SIGNED_URL_TTL_SECONDS: int = 600  # máximo 10 minutos

    # --- PAC ---
    PAC_PROVIDER: Literal["sandbox", "sw"] = "sandbox"
    PAC_URL: str = "https://services.test.sw.com.mx"
    PAC_USER: str | None = None
    PAC_PASSWORD: str | None = None
    PAC_TOKEN: str | None = None
    PAC_WEBHOOK_SECRET: str = ""
    SANDBOX_CANCEL_DELAY_SECONDS: int = 4

    # --- Correo ---
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025  # Mailpit en desarrollo
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_STARTTLS: bool = False
    SMTP_SSL: bool = False
    SMTP_FROM: str = "Facturación <facturacion@localhost>"
    AUTO_EMAIL_ON_STAMP: bool = True

    # --- Reglas de negocio ---
    HIGH_AMOUNT_THRESHOLD: Decimal = Decimal("100000")
    CASH_DEDUCTIBLE_LIMIT: Decimal = Decimal("2000")
    SELF_SERVICE_TICKET_DAYS: int = 30

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _split_origins(cls, v):
        if isinstance(v, str) and not v.startswith("["):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def _secrets(self):
        secrets_dir = BASE_DIR / ".secrets"
        if self.ENV == "production":
            missing = [k for k in ("JWT_SECRET", "MASTER_KEY_B64", "PAC_WEBHOOK_SECRET") if not getattr(self, k)]
            if missing:
                raise ValueError(f"Variables obligatorias en producción: {', '.join(missing)}")
        else:
            # En desarrollo se generan y persisten secretos locales para no frenar la iteración.
            secrets_dir.mkdir(exist_ok=True)
            for name, gen in (
                ("JWT_SECRET", lambda: secrets.token_urlsafe(48)),
                ("MASTER_KEY_B64", lambda: base64.b64encode(os.urandom(32)).decode()),
                ("PAC_WEBHOOK_SECRET", lambda: secrets.token_urlsafe(32)),
            ):
                if not getattr(self, name):
                    f = secrets_dir / f"{name.lower()}.txt"
                    if not f.exists():
                        f.write_text(gen())
                    object.__setattr__(self, name, f.read_text().strip())
        key = base64.b64decode(self.MASTER_KEY_B64)
        if len(key) != 32:
            raise ValueError("MASTER_KEY_B64 debe decodificar a 32 bytes (AES-256)")
        return self

    @property
    def master_key(self) -> bytes:
        return base64.b64decode(self.MASTER_KEY_B64)

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
