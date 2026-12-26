"""Esquema relacional single-tenant (sin business_id, sin RLS).

Montos: tipo Money → numeric(18,6) en PostgreSQL. En SQLite (solo desarrollo) se guarda
como texto para no perder precisión: jamás se usa float.
"""
from __future__ import annotations

import enum
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    Text,
    TypeDecorator,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

Json = JSON().with_variant(JSONB(), "postgresql")
SIX = Decimal("0.000001")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Money(TypeDecorator):
    """Decimal exacto: numeric(18,6) en PostgreSQL; texto en SQLite."""

    impl = Numeric(18, 6)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "sqlite":
            return dialect.type_descriptor(String(40))
        return dialect.type_descriptor(Numeric(18, 6, asdecimal=True))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, float):
            raise TypeError("Prohibido usar float en montos: usa Decimal")
        d = Decimal(str(value)).quantize(SIX)
        return str(d) if dialect.name == "sqlite" else d

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return Decimal(str(value))


class UTCDateTime(TypeDecorator):
    """DateTime siempre consciente de zona (UTC), también en SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class Base(DeclarativeBase):
    pass


class Role(str, enum.Enum):
    admin = "admin"
    operativo = "operativo"
    contador = "contador"


class InvoiceStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    STAMPING_PENDING = "STAMPING_PENDING"
    STAMPED = "STAMPED"
    REJECTED = "REJECTED"
    CANCEL_PENDING = "CANCEL_PENDING"
    CANCELLED = "CANCELLED"


class CompanyProfile(Base):
    """Perfil fiscal único de la empresa emisora (fila única garantizada por CHECK id = 1)."""

    __tablename__ = "company_profile"
    __table_args__ = (CheckConstraint("id = 1", name="ck_company_profile_single_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    rfc: Mapped[str] = mapped_column(String(13))
    legal_name: Mapped[str] = mapped_column(String(300))
    trade_name: Mapped[str | None] = mapped_column(String(200))
    tax_regime: Mapped[str] = mapped_column(String(3))
    zip_code: Mapped[str] = mapped_column(String(5))
    email: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(Text)
    series_income: Mapped[str] = mapped_column(String(10), default="F")
    series_egress: Mapped[str] = mapped_column(String(10), default="NC")
    series_payment: Mapped[str] = mapped_column(String(10), default="P")
    next_folio_income: Mapped[int] = mapped_column(Integer, default=1)
    next_folio_egress: Mapped[int] = mapped_column(Integer, default=1)
    next_folio_payment: Mapped[int] = mapped_column(Integer, default=1)
    # Paquete CSD cifrado (AES-256-GCM: nonce ‖ ciphertext ‖ tag)
    csd_cer_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    csd_key_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    csd_password_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    csd_serial: Mapped[str | None] = mapped_column(String(20))
    csd_valid_from: Mapped[datetime | None] = mapped_column(UTCDateTime)
    csd_valid_to: Mapped[datetime | None] = mapped_column(UTCDateTime)
    csd_uploaded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role in ('admin','operativo','contador')", name="ck_users_role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    totp_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rfc: Mapped[str] = mapped_column(String(13), index=True)
    legal_name: Mapped[str] = mapped_column(String(300))
    zip_code: Mapped[str] = mapped_column(String(5))
    tax_regime: Mapped[str] = mapped_column(String(3))
    cfdi_use: Mapped[str] = mapped_column(String(4), default="G03")
    email: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(30))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sku: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(String(1000))
    sat_product_code: Mapped[str] = mapped_column(String(8))
    sat_unit_code: Mapped[str] = mapped_column(String(3))
    unit_name: Mapped[str | None] = mapped_column(String(20))
    unit_price: Mapped[Decimal] = mapped_column(Money)
    tax_object: Mapped[str] = mapped_column(String(2), default="02")
    iva_rate: Mapped[str | None] = mapped_column(String(10), default="0.160000")  # o 'EXENTO'
    ieps_rate: Mapped[Decimal | None] = mapped_column(Money)
    isr_withholding_rate: Mapped[Decimal | None] = mapped_column(Money)
    iva_withholding_rate: Mapped[Decimal | None] = mapped_column(Money)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint(
            "status in ('DRAFT','VALIDATED','STAMPING_PENDING','STAMPED','REJECTED','CANCEL_PENDING','CANCELLED')",
            name="ck_invoices_status",
        ),
        CheckConstraint("cfdi_type in ('I','E','P')", name="ck_invoices_type"),
        Index("ix_invoices_status_created", "status", "created_at"),
        Index("ix_invoices_stamped_at", "stamped_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cfdi_type: Mapped[str] = mapped_column(String(1), default="I")
    status: Mapped[str] = mapped_column(String(20), default=InvoiceStatus.DRAFT.value)
    origin: Mapped[str] = mapped_column(String(20), default="panel")  # panel | autoservicio
    series: Mapped[str | None] = mapped_column(String(10))
    folio: Mapped[int | None] = mapped_column(Integer)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"))
    receiver_rfc: Mapped[str] = mapped_column(String(13))
    receiver_name: Mapped[str] = mapped_column(String(300))
    receiver_zip: Mapped[str] = mapped_column(String(5))
    receiver_regime: Mapped[str] = mapped_column(String(3))
    cfdi_use: Mapped[str] = mapped_column(String(4))
    receiver_email: Mapped[str | None] = mapped_column(String(200))
    payment_form: Mapped[str | None] = mapped_column(String(2))
    payment_method: Mapped[str | None] = mapped_column(String(3))
    currency: Mapped[str] = mapped_column(String(3), default="MXN")
    exchange_rate: Mapped[Decimal | None] = mapped_column(Money)
    export_code: Mapped[str] = mapped_column(String(2), default="01")
    payment_conditions: Mapped[str | None] = mapped_column(String(1000))
    related_type: Mapped[str | None] = mapped_column(String(2))
    related_uuids: Mapped[list | None] = mapped_column(Json)
    global_info: Mapped[dict | None] = mapped_column(Json)
    payment_data: Mapped[dict | None] = mapped_column(Json)  # Complemento Pagos 2.0
    notes: Mapped[str | None] = mapped_column(Text)
    subtotal: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    discount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_transferred: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total_withheld: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    amount_paid: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # saldo PPD
    preflight: Mapped[dict | None] = mapped_column(Json)
    snapshot: Mapped[dict | None] = mapped_column(Json)
    uuid: Mapped[str | None] = mapped_column(String(36), unique=True)
    issued_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    stamped_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    xml_key: Mapped[str | None] = mapped_column(String(300))
    pdf_key: Mapped[str | None] = mapped_column(String(300))
    pac_error_code: Mapped[str | None] = mapped_column(String(50))
    pac_error_message: Mapped[str | None] = mapped_column(Text)
    stamp_attempts: Mapped[int] = mapped_column(Integer, default=0)
    cancel_reason: Mapped[str | None] = mapped_column(String(2))
    cancel_substitute_uuid: Mapped[str | None] = mapped_column(String(36))
    cancel_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancel_ack_key: Mapped[str | None] = mapped_column(String(300))
    cancel_message: Mapped[str | None] = mapped_column(Text)
    public_token: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    items: Mapped[list[InvoiceItem]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceItem.position", lazy="selectin"
    )
    customer: Mapped[Customer | None] = relationship(lazy="selectin")


class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    position: Mapped[int] = mapped_column(Integer, default=0)
    sku: Mapped[str | None] = mapped_column(String(100))
    sat_product_code: Mapped[str] = mapped_column(String(8))
    sat_unit_code: Mapped[str] = mapped_column(String(3))
    unit_name: Mapped[str | None] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(1000))
    quantity: Mapped[Decimal] = mapped_column(Money)
    unit_price: Mapped[Decimal] = mapped_column(Money)
    discount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    tax_object: Mapped[str] = mapped_column(String(2), default="02")
    iva_rate: Mapped[str | None] = mapped_column(String(10))
    ieps_rate: Mapped[Decimal | None] = mapped_column(Money)
    isr_withholding_rate: Mapped[Decimal | None] = mapped_column(Money)
    iva_withholding_rate: Mapped[Decimal | None] = mapped_column(Money)
    amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))

    invoice: Mapped[Invoice] = relationship(back_populates="items")


class PaymentAllocation(Base):
    """Relación entre un CFDI de Pago (P) y la factura PPD que liquida."""

    __tablename__ = "payment_allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    related_invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id", ondelete="RESTRICT"), index=True)
    installment: Mapped[int] = mapped_column(Integer)
    previous_balance: Mapped[Decimal] = mapped_column(Money)
    amount_paid: Mapped[Decimal] = mapped_column(Money)
    remaining_balance: Mapped[Decimal] = mapped_column(Money)


class SelfServiceTicket(Base):
    """Ticket de venta facturable por el cliente vía enlace seguro o QR."""

    __tablename__ = "selfservice_tickets"
    __table_args__ = (
        CheckConstraint("status in ('OPEN','INVOICED','EXPIRED','VOID')", name="ck_ticket_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    reference: Mapped[str | None] = mapped_column(String(100))
    items: Mapped[list] = mapped_column(Json)
    total: Mapped[Decimal] = mapped_column(Money)
    payment_form: Mapped[str] = mapped_column(String(2), default="01")
    status: Mapped[str] = mapped_column(String(10), default="OPEN")
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(36), primary_key=True)
    scope: Mapped[str] = mapped_column(String(50))
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"))
    response: Mapped[dict | None] = mapped_column(Json)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditLog(Base):
    """Bitácora append-only: triggers en BD bloquean UPDATE/DELETE. Encadenada por hash."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[str] = mapped_column(String(40), index=True)  # ISO 8601 UTC
    user_id: Mapped[int | None] = mapped_column(Integer)
    user_email: Mapped[str | None] = mapped_column(String(200))
    ip: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(50), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(50))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict | None] = mapped_column(Json)
    payload_hash: Mapped[str] = mapped_column(String(64))
    prev_hash: Mapped[str] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64))


class SatPostalCode(Base):
    __tablename__ = "sat_postal_codes"

    code: Mapped[str] = mapped_column(String(5), primary_key=True)
    state: Mapped[str | None] = mapped_column(String(5))
