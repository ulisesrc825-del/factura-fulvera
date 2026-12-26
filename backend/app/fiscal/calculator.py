"""Motor de cálculo CFDI 4.0 con decimal.Decimal (sin float, redondeo ROUND_HALF_UP).

Reglas:
- Importe = Cantidad × ValorUnitario (2 decimales, moneda MXN).
- Base del impuesto = Importe − Descuento.
- IEPS se calcula primero; la base del IVA incluye el IEPS trasladado.
- Retenciones (ISR / IVA) sobre la base sin IEPS.
- Resumen del comprobante agrupado por Impuesto + TipoFactor + TasaOCuota.
- Total = SubTotal − Descuento + Trasladados − Retenidos.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

TWO = Decimal("0.01")
SIX = Decimal("0.000001")
ZERO = Decimal("0")

IVA, ISR, IEPS = "002", "001", "003"


def D(v) -> Decimal:
    if v is None or v == "":
        return ZERO
    if isinstance(v, float):
        raise TypeError("Prohibido float: usa str o Decimal")
    try:
        return Decimal(str(v))
    except InvalidOperation as e:
        raise ValueError(f"Monto inválido: {v!r}") from e


def q2(v: Decimal) -> Decimal:
    return v.quantize(TWO, rounding=ROUND_HALF_UP)


def q6(v: Decimal) -> Decimal:
    return v.quantize(SIX, rounding=ROUND_HALF_UP)


def rate_or_none(v) -> Decimal | None:
    if v is None or v == "" or str(v).upper() == "EXENTO":
        return None
    return q6(D(v))


@dataclass
class TaxLine:
    tax: str  # 001 ISR, 002 IVA, 003 IEPS
    factor: str  # Tasa | Cuota | Exento
    rate: Decimal | None
    base: Decimal
    amount: Decimal | None

    def key(self):
        return (self.tax, self.factor, self.rate)

    def as_dict(self) -> dict:
        return {
            "tax": self.tax,
            "factor": self.factor,
            "rate": None if self.rate is None else f"{self.rate:.6f}",
            "base": f"{self.base:.2f}",
            "amount": None if self.amount is None else f"{self.amount:.2f}",
        }


@dataclass
class ItemResult:
    amount: Decimal
    discount: Decimal
    base: Decimal
    transfers: list[TaxLine] = field(default_factory=list)
    withholdings: list[TaxLine] = field(default_factory=list)


@dataclass
class Totals:
    subtotal: Decimal
    discount: Decimal
    total_transferred: Decimal
    total_withheld: Decimal
    total: Decimal
    transfers: list[TaxLine]
    withholdings: list[TaxLine]
    items: list[ItemResult]
    has_taxable_transfer: bool

    def as_dict(self) -> dict:
        return {
            "subtotal": f"{self.subtotal:.2f}",
            "discount": f"{self.discount:.2f}",
            "total_transferred": f"{self.total_transferred:.2f}",
            "total_withheld": f"{self.total_withheld:.2f}",
            "total": f"{self.total:.2f}",
            "transfers": [t.as_dict() for t in self.transfers],
            "withholdings": [t.as_dict() for t in self.withholdings],
            "items": [
                {
                    "amount": f"{i.amount:.2f}",
                    "discount": f"{i.discount:.2f}",
                    "base": f"{i.base:.2f}",
                    "transfers": [t.as_dict() for t in i.transfers],
                    "withholdings": [t.as_dict() for t in i.withholdings],
                }
                for i in self.items
            ],
        }


def compute_item(
    quantity, unit_price, discount=None, tax_object="02", iva_rate=None, ieps_rate=None,
    isr_withholding_rate=None, iva_withholding_rate=None,
) -> ItemResult:
    qty, price, disc = D(quantity), D(unit_price), q2(D(discount))
    amount = q2(qty * price)
    base = amount - disc
    res = ItemResult(amount=amount, discount=disc, base=base)
    if tax_object != "02":
        return res

    ieps_amount = ZERO
    r_ieps = rate_or_none(ieps_rate)
    if r_ieps is not None and r_ieps > 0:
        ieps_amount = q2(base * r_ieps)
        res.transfers.append(TaxLine(IEPS, "Tasa", r_ieps, base, ieps_amount))

    iva_base = base + ieps_amount
    if iva_rate is not None and str(iva_rate).upper() == "EXENTO":
        res.transfers.append(TaxLine(IVA, "Exento", None, iva_base, None))
    elif iva_rate not in (None, ""):
        r = q6(D(iva_rate))
        res.transfers.append(TaxLine(IVA, "Tasa", r, iva_base, q2(iva_base * r)))

    r_isr = rate_or_none(isr_withholding_rate)
    if r_isr:
        res.withholdings.append(TaxLine(ISR, "Tasa", r_isr, base, q2(base * r_isr)))
    r_ivar = rate_or_none(iva_withholding_rate)
    if r_ivar:
        res.withholdings.append(TaxLine(IVA, "Tasa", r_ivar, base, q2(base * r_ivar)))
    return res


def compute_totals(items: list[dict]) -> Totals:
    results = [
        compute_item(
            i.get("quantity"), i.get("unit_price"), i.get("discount"), i.get("tax_object", "02"),
            i.get("iva_rate"), i.get("ieps_rate"), i.get("isr_withholding_rate"), i.get("iva_withholding_rate"),
        )
        for i in items
    ]
    subtotal = sum((r.amount for r in results), ZERO)
    discount = sum((r.discount for r in results), ZERO)

    grouped_t: dict[tuple, TaxLine] = {}
    for r in results:
        for t in r.transfers:
            g = grouped_t.setdefault(t.key(), TaxLine(t.tax, t.factor, t.rate, ZERO, None if t.amount is None else ZERO))
            g.base += t.base
            if t.amount is not None:
                g.amount += t.amount
    grouped_w: dict[str, TaxLine] = {}
    for r in results:
        for t in r.withholdings:
            g = grouped_w.setdefault(t.tax, TaxLine(t.tax, "Tasa", None, ZERO, ZERO))
            g.base += t.base
            g.amount += t.amount

    transfers = sorted(grouped_t.values(), key=lambda t: (t.tax, t.factor, t.rate or ZERO))
    withholdings = sorted(grouped_w.values(), key=lambda t: t.tax)
    total_t = sum((t.amount for t in transfers if t.amount is not None), ZERO)
    total_w = sum((t.amount for t in withholdings), ZERO)
    total = q2(subtotal - discount + total_t - total_w)
    return Totals(
        subtotal=q2(subtotal), discount=q2(discount), total_transferred=q2(total_t), total_withheld=q2(total_w),
        total=total, transfers=transfers, withholdings=withholdings, items=results,
        has_taxable_transfer=any(t.factor != "Exento" for t in transfers),
    )


def fmt_money(v: Decimal) -> str:
    return f"{q2(v):.2f}"


def fmt_qty(v: Decimal) -> str:
    """Cantidad/ValorUnitario: mínimo 2 y máximo 6 decimales."""
    v = q6(D(v))
    s = f"{v:.6f}".rstrip("0")
    whole, _, frac = s.partition(".")
    return f"{whole}.{frac.ljust(2, '0')}"
