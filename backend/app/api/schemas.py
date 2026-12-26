from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, field_validator

RoleT = Literal["admin", "operativo", "contador"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _dec(v):
    if v == "":
        return None
    if isinstance(v, float):  # nunca float: se convierte vía su representación textual
        return Decimal(str(v))
    return v


Dec = Annotated[Decimal, BeforeValidator(_dec)]
OptDec = Annotated[Decimal | None, BeforeValidator(_dec)]


class LoginIn(Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class MfaIn(Strict):
    mfa_token: str
    code: str = Field(min_length=6, max_length=8)


class ChangePasswordIn(Strict):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)


class UserCreate(Strict):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    role: RoleT
    password: str = Field(min_length=10, max_length=200)


class UserUpdate(Strict):
    full_name: str | None = None
    role: RoleT | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=10, max_length=200)


class CompanyIn(Strict):
    rfc: str = Field(min_length=12, max_length=13)
    legal_name: str = Field(min_length=2, max_length=300)
    trade_name: str | None = Field(default=None, max_length=200)
    tax_regime: str = Field(min_length=3, max_length=3)
    zip_code: str = Field(pattern=r"^\d{5}$")
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=500)
    series_income: str = Field(default="F", pattern=r"^[A-Za-z0-9]{1,10}$")
    series_egress: str = Field(default="NC", pattern=r"^[A-Za-z0-9]{1,10}$")
    series_payment: str = Field(default="P", pattern=r"^[A-Za-z0-9]{1,10}$")


class CustomerIn(Strict):
    rfc: str = Field(min_length=12, max_length=13)
    legal_name: str = Field(min_length=1, max_length=300)
    zip_code: str = Field(pattern=r"^\d{5}$")
    tax_regime: str = Field(min_length=3, max_length=3)
    cfdi_use: str = Field(default="G03", max_length=4)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("email", mode="before")
    @classmethod
    def _empty_email(cls, v):
        return v or None


class ProductIn(Strict):
    sku: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=1000)
    sat_product_code: str = Field(pattern=r"^\d{8}$")
    sat_unit_code: str = Field(min_length=1, max_length=3)
    unit_name: str | None = Field(default=None, max_length=20)
    unit_price: Dec = Field(ge=0, max_digits=18, decimal_places=6)
    tax_object: Literal["01", "02", "03", "04"] = "02"
    iva_rate: str | None = "0.160000"
    ieps_rate: OptDec = None
    isr_withholding_rate: OptDec = None
    iva_withholding_rate: OptDec = None
    is_active: bool = True


class ItemIn(Strict):
    product_id: int | None = None
    sku: str | None = Field(default=None, max_length=100)
    sat_product_code: str = Field(max_length=8)
    sat_unit_code: str = Field(max_length=3)
    unit_name: str | None = Field(default=None, max_length=20)
    description: str = Field(max_length=1000)
    quantity: Dec = Field(max_digits=18, decimal_places=6)
    unit_price: Dec = Field(max_digits=18, decimal_places=6)
    discount: Dec = Field(default=Decimal("0"), max_digits=18, decimal_places=6)
    tax_object: Literal["01", "02", "03", "04"] = "02"
    iva_rate: str | None = "0.160000"
    ieps_rate: OptDec = None
    isr_withholding_rate: OptDec = None
    iva_withholding_rate: OptDec = None


class GlobalInfoIn(Strict):
    periodicity: str = Field(pattern=r"^0[1-5]$")
    months: str = Field(pattern=r"^(0[1-9]|1[0-8])$")
    year: int = Field(ge=2022, le=2100)


class InvoiceIn(Strict):
    cfdi_type: Literal["I", "E"] = "I"
    customer_id: int | None = None
    receiver_rfc: str = Field(max_length=13)
    receiver_name: str = Field(max_length=300)
    receiver_zip: str = Field(max_length=5)
    receiver_regime: str = Field(max_length=3)
    cfdi_use: str = Field(max_length=4)
    receiver_email: EmailStr | None = None
    payment_form: str | None = Field(default="03", max_length=2)
    payment_method: str | None = Field(default="PUE", max_length=3)
    currency: str = "MXN"
    exchange_rate: OptDec = None
    payment_conditions: str | None = Field(default=None, max_length=1000)
    related_type: str | None = None
    related_uuids: list[str] = []
    global_info: GlobalInfoIn | None = None
    notes: str | None = Field(default=None, max_length=2000)
    items: list[ItemIn] = Field(default_factory=list, max_length=500)
    save_customer: bool = False

    @field_validator("receiver_email", mode="before")
    @classmethod
    def _empty_email(cls, v):
        return v or None


class StampIn(Strict):
    confirm_warnings: bool = False


class CancelIn(Strict):
    reason: Literal["01", "02", "03", "04"]
    substitute_uuid: str | None = None


class PaymentIn(Strict):
    payment_date: datetime
    payment_form: str = Field(pattern=r"^\d{2}$")
    amount: Dec = Field(gt=0, max_digits=18, decimal_places=2)
    operation_number: str | None = Field(default=None, max_length=100)


class EmailIn(Strict):
    to: EmailStr


class TicketItemIn(Strict):
    product_id: int
    quantity: Dec = Field(gt=0, max_digits=18, decimal_places=6)
    unit_price: OptDec = None  # override opcional


class TicketIn(Strict):
    reference: str | None = Field(default=None, max_length=100)
    payment_form: str = Field(default="01", pattern=r"^\d{2}$")
    items: list[TicketItemIn] = Field(min_length=1, max_length=200)
    expires_days: int | None = Field(default=None, ge=1, le=365)


class PublicReceiverIn(Strict):
    rfc: str = Field(min_length=12, max_length=13)
    legal_name: str = Field(min_length=1, max_length=300)
    zip_code: str = Field(max_length=5)
    tax_regime: str = Field(max_length=3)
    cfdi_use: str = Field(max_length=4)
    email: EmailStr | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _empty_email(cls, v):
        return v or None


class TicketLookupIn(Strict):
    code: str = Field(min_length=4, max_length=16)
    total: Dec
