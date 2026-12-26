"""Cierre y desglose mensual SAT: conciliación de IVA, cancelaciones y complementos de pago."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..fiscal.calculator import D, q2
from ..fiscal.cfdi_xml import payment_tax_breakdown
from ..models import Invoice, InvoiceStatus as S
from .storage import get_storage

ZERO = Decimal("0")
VIGENTE = (S.STAMPED.value, S.CANCEL_PENDING.value)
ISSUED = (S.STAMPED.value, S.CANCEL_PENDING.value, S.CANCELLED.value)


def period_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    tz = ZoneInfo(settings.TIMEZONE)
    start = datetime(year, month, 1, tzinfo=tz)
    end = datetime(year + (month == 12), 1 if month == 12 else month + 1, 1, tzinfo=tz)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def _bucket():
    return {"count": 0, "subtotal": ZERO, "discount": ZERO, "base_16": ZERO, "iva_16": ZERO, "base_8": ZERO,
            "iva_8": ZERO, "base_0": ZERO, "base_exento": ZERO, "ieps": ZERO, "ret_isr": ZERO, "ret_iva": ZERO,
            "total": ZERO}


def invoice_breakdown(inv: Invoice) -> dict:
    b = _bucket()
    tot = (inv.snapshot or {}).get("totales", {})
    b["count"] = 1
    b["subtotal"] = D(tot.get("subtotal"))
    b["discount"] = D(tot.get("descuento"))
    b["total"] = D(tot.get("total"))
    for t in tot.get("traslados", []):
        if t["tax"] == "002":
            if t["factor"] == "Exento":
                b["base_exento"] += D(t["base"])
            elif t["rate"] == "0.160000":
                b["base_16"] += D(t["base"])
                b["iva_16"] += D(t["amount"])
            elif t["rate"] == "0.080000":
                b["base_8"] += D(t["base"])
                b["iva_8"] += D(t["amount"])
            elif t["rate"] == "0.000000":
                b["base_0"] += D(t["base"])
        elif t["tax"] == "003" and t.get("amount"):
            b["ieps"] += D(t["amount"])
    for t in tot.get("retenciones", []):
        if t["tax"] == "001":
            b["ret_isr"] += D(t["amount"])
        elif t["tax"] == "002":
            b["ret_iva"] += D(t["amount"])
    return b


def _add(acc: dict, b: dict) -> None:
    for k, v in b.items():
        acc[k] += v


def _fmt(b: dict) -> dict:
    return {k: (v if k == "count" else f"{q2(v):.2f}") for k, v in b.items()}


async def monthly(db: AsyncSession, year: int, month: int) -> dict:
    start, end = period_bounds(year, month)
    issued = (await db.execute(select(Invoice).where(
        Invoice.status.in_(ISSUED), Invoice.issued_at >= start, Invoice.issued_at < end).order_by(Invoice.issued_at))).scalars().all()
    cancelled = (await db.execute(select(Invoice).where(
        Invoice.status == S.CANCELLED.value, Invoice.cancelled_at >= start, Invoice.cancelled_at < end))).scalars().all()

    ingresos, egresos, ingresos_pue = _bucket(), _bucket(), _bucket()
    pagos = {"count": 0, "amount": ZERO, "base_16": ZERO, "iva_16": ZERO, "base_8": ZERO, "iva_8": ZERO,
             "base_0": ZERO, "base_exento": ZERO}
    ppd_pending = ZERO
    rows = []
    for inv in issued:
        vigente = inv.status in VIGENTE
        b = invoice_breakdown(inv) if inv.cfdi_type != "P" else _bucket()
        if inv.cfdi_type == "P":
            pd = inv.payment_data or {}
            if vigente:
                pagos["count"] += 1
                pagos["amount"] += D(pd.get("amount"))
                for doc in pd.get("documents", []):
                    transfers, _ = payment_tax_breakdown(doc)
                    for t in transfers:
                        if t["tax"] != "002":
                            continue
                        if t["factor"] == "Exento":
                            pagos["base_exento"] += t["base"]
                        else:
                            sfx = {"0.160000": "16", "0.080000": "8", "0.000000": "0"}.get(t["rate"])
                            if sfx:
                                pagos[f"base_{sfx}"] += t["base"]
                                if sfx != "0":
                                    pagos[f"iva_{sfx}"] += t["amount"]
        elif vigente:
            if inv.cfdi_type == "I":
                _add(ingresos, b)
                if inv.payment_method == "PUE":
                    _add(ingresos_pue, b)
                else:
                    ppd_pending += inv.total - (inv.amount_paid or ZERO)
            else:
                _add(egresos, b)
        rows.append(_row(inv, b))

    iva_facturado = ingresos["iva_16"] + ingresos["iva_8"] - egresos["iva_16"] - egresos["iva_8"]
    iva_cobrado = (ingresos_pue["iva_16"] + ingresos_pue["iva_8"] + pagos["iva_16"] + pagos["iva_8"]
                   - egresos["iva_16"] - egresos["iva_8"])
    return {
        "period": f"{year:04d}-{month:02d}",
        "ingresos": _fmt(ingresos),
        "egresos": _fmt(egresos),
        "pagos": {k: (v if k == "count" else f"{q2(v):.2f}") for k, v in pagos.items()},
        "cancelaciones": {"count": len(cancelled), "total": f"{q2(sum((c.total for c in cancelled), ZERO)):.2f}"},
        "iva": {
            "trasladado_ingresos": f"{q2(ingresos['iva_16'] + ingresos['iva_8']):.2f}",
            "trasladado_egresos": f"{q2(egresos['iva_16'] + egresos['iva_8']):.2f}",
            "neto_facturado": f"{q2(iva_facturado):.2f}",
            "efectivamente_cobrado": f"{q2(iva_cobrado):.2f}",
            "retenido": f"{q2(ingresos['ret_iva'] - egresos['ret_iva']):.2f}",
        },
        "isr_retenido": f"{q2(ingresos['ret_isr'] - egresos['ret_isr']):.2f}",
        "base_gravable_neta": f"{q2(ingresos['base_16'] + ingresos['base_8'] - egresos['base_16'] - egresos['base_8']):.2f}",
        "ppd_saldo_pendiente": f"{q2(ppd_pending):.2f}",
        "rows": rows,
        "cancelled_rows": [_row(c, invoice_breakdown(c) if c.cfdi_type != "P" else _bucket()) for c in cancelled],
    }


def _row(inv: Invoice, b: dict) -> dict:
    tz = ZoneInfo(settings.TIMEZONE)
    return {
        "id": inv.id, "type": inv.cfdi_type, "series": inv.series, "folio": inv.folio, "uuid": inv.uuid,
        "issued_at": inv.issued_at.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S") if inv.issued_at else None,
        "receiver_rfc": inv.receiver_rfc, "receiver_name": inv.receiver_name, "cfdi_use": inv.cfdi_use,
        "payment_method": inv.payment_method, "payment_form": inv.payment_form or (inv.payment_data or {}).get("payment_form"),
        "status": inv.status,
        "cancelled_at": inv.cancelled_at.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S") if inv.cancelled_at else None,
        "cancel_reason": inv.cancel_reason,
        **_fmt(b),
        "total": f"{q2(b['total'] if inv.cfdi_type != 'P' else D((inv.payment_data or {}).get('amount'))):.2f}",
    }


CSV_COLUMNS = [
    ("type", "TipoDeComprobante"), ("series", "Serie"), ("folio", "Folio"), ("uuid", "UUID"), ("issued_at", "Fecha"),
    ("receiver_rfc", "Receptor.Rfc"), ("receiver_name", "Receptor.Nombre"), ("cfdi_use", "Receptor.UsoCFDI"),
    ("payment_method", "MetodoPago"), ("payment_form", "FormaPago"), ("subtotal", "SubTotal"), ("discount", "Descuento"),
    ("base_16", "Traslado.002.Tasa0.160000.Base"), ("iva_16", "Traslado.002.Tasa0.160000.Importe"),
    ("base_8", "Traslado.002.Tasa0.080000.Base"), ("iva_8", "Traslado.002.Tasa0.080000.Importe"),
    ("base_0", "Traslado.002.Tasa0.000000.Base"), ("base_exento", "Traslado.002.Exento.Base"),
    ("ieps", "Traslado.003.Importe"), ("ret_isr", "Retencion.001.Importe"), ("ret_iva", "Retencion.002.Importe"),
    ("total", "Total"), ("status", "Estatus"), ("cancelled_at", "FechaCancelacion"), ("cancel_reason", "MotivoCancelacion"),
]


def to_csv(rows: list[dict]) -> bytes:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([c[1] for c in CSV_COLUMNS])
    for r in rows:
        w.writerow(["" if r.get(k) is None else r.get(k) for k, _ in CSV_COLUMNS])
    return ("\ufeff" + out.getvalue()).encode("utf-8")


async def monthly_package(db: AsyncSession, year: int, month: int) -> tuple[bytes, dict]:
    rep = await monthly(db, year, month)
    start, end = period_bounds(year, month)
    invs = (await db.execute(select(Invoice).where(
        Invoice.xml_key.isnot(None),
        or_(and_(Invoice.issued_at >= start, Invoice.issued_at < end),
            and_(Invoice.cancelled_at >= start, Invoice.cancelled_at < end))))).scalars().all()
    storage = get_storage()
    buf = io.BytesIO()
    folder = {"I": "ingresos", "E": "egresos", "P": "pagos"}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for inv in invs:
            sub = "cancelados" if inv.status == S.CANCELLED.value else "vigentes"
            z.writestr(f"{sub}/{folder[inv.cfdi_type]}/{inv.series or ''}{inv.folio or ''}_{inv.uuid}.xml",
                       await storage.get(inv.xml_key))
            if inv.cancel_ack_key:
                z.writestr(f"cancelados/acuses/{inv.uuid}_acuse.xml", await storage.get(inv.cancel_ack_key))
        z.writestr(f"reporte_{rep['period']}.csv", to_csv(rep["rows"] + [
            r for r in rep["cancelled_rows"] if r["id"] not in {x["id"] for x in rep["rows"]}]))
        summary = {k: v for k, v in rep.items() if k not in ("rows", "cancelled_rows")}
        z.writestr("resumen.json", json.dumps(summary, ensure_ascii=False, indent=2))
    return buf.getvalue(), {"files": len(invs), "period": rep["period"]}
