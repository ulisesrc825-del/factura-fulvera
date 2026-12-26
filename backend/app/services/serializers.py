"""Serialización explícita: los Decimal salen como string (nunca float)."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from ..fiscal import catalogs as cat
from ..fiscal.state_machine import EDITABLE, LABELS, TRANSITIONS


def s(v):
    if v is None:
        return None
    if isinstance(v, Decimal):
        t = format(v, "f")
        return t.rstrip("0").rstrip(".") if "." in t else t
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).isoformat()
    return v


def r6(v) -> str | None:
    return None if v is None else f"{Decimal(v):.6f}"


def m2(v) -> str | None:
    return None if v is None else f"{Decimal(v):.2f}"


def user_out(u) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "is_active": u.is_active,
            "totp_enabled": u.totp_enabled, "must_change_password": u.must_change_password,
            "last_login_at": s(u.last_login_at), "created_at": s(u.created_at)}


def company_out(c) -> dict | None:
    if c is None:
        return None
    reg = cat.REGIMENES.get(c.tax_regime)
    return {
        "rfc": c.rfc, "legal_name": c.legal_name, "trade_name": c.trade_name, "tax_regime": c.tax_regime,
        "tax_regime_label": reg[0] if reg else None, "zip_code": c.zip_code, "email": c.email, "phone": c.phone,
        "address": c.address, "series_income": c.series_income, "series_egress": c.series_egress,
        "series_payment": c.series_payment, "next_folio_income": c.next_folio_income,
        "next_folio_egress": c.next_folio_egress, "next_folio_payment": c.next_folio_payment,
        "csd": {
            "loaded": bool(c.csd_cer_enc), "serial": c.csd_serial, "valid_from": s(c.csd_valid_from),
            "valid_to": s(c.csd_valid_to), "uploaded_at": s(c.csd_uploaded_at),
        },
        "updated_at": s(c.updated_at),
    }


def customer_out(c) -> dict:
    return {"id": c.id, "rfc": c.rfc, "legal_name": c.legal_name, "zip_code": c.zip_code, "tax_regime": c.tax_regime,
            "cfdi_use": c.cfdi_use, "email": c.email, "phone": c.phone, "notes": c.notes, "is_active": c.is_active,
            "created_at": s(c.created_at)}


def product_out(p) -> dict:
    return {"id": p.id, "sku": p.sku, "description": p.description, "sat_product_code": p.sat_product_code,
            "sat_unit_code": p.sat_unit_code, "unit_name": p.unit_name, "unit_price": s(p.unit_price),
            "tax_object": p.tax_object, "iva_rate": p.iva_rate, "ieps_rate": r6(p.ieps_rate),
            "isr_withholding_rate": r6(p.isr_withholding_rate), "iva_withholding_rate": r6(p.iva_withholding_rate),
            "is_active": p.is_active}


def item_out(i) -> dict:
    return {"id": i.id, "product_id": i.product_id, "position": i.position, "sku": i.sku,
            "sat_product_code": i.sat_product_code, "sat_unit_code": i.sat_unit_code, "unit_name": i.unit_name,
            "description": i.description, "quantity": s(i.quantity), "unit_price": s(i.unit_price),
            "discount": s(i.discount), "tax_object": i.tax_object, "iva_rate": i.iva_rate, "ieps_rate": r6(i.ieps_rate),
            "isr_withholding_rate": r6(i.isr_withholding_rate), "iva_withholding_rate": r6(i.iva_withholding_rate),
            "amount": m2(i.amount)}


def invoice_out(inv, detail: bool = False) -> dict:
    out = {
        "id": inv.id, "cfdi_type": inv.cfdi_type, "status": inv.status, "status_label": LABELS.get(inv.status),
        "origin": inv.origin, "series": inv.series, "folio": inv.folio, "uuid": inv.uuid,
        "receiver_rfc": inv.receiver_rfc, "receiver_name": inv.receiver_name, "total": m2(inv.total),
        "subtotal": m2(inv.subtotal), "currency": inv.currency, "payment_method": inv.payment_method,
        "created_at": s(inv.created_at), "stamped_at": s(inv.stamped_at), "cancelled_at": s(inv.cancelled_at),
        "preflight_status": (inv.preflight or {}).get("status"),
        "balance": m2(inv.total - (inv.amount_paid or 0)) if inv.payment_method == "PPD" else None,
    }
    if detail:
        out.update({
            "customer_id": inv.customer_id, "receiver_zip": inv.receiver_zip, "receiver_regime": inv.receiver_regime,
            "cfdi_use": inv.cfdi_use, "receiver_email": inv.receiver_email, "payment_form": inv.payment_form,
            "exchange_rate": s(inv.exchange_rate), "export_code": inv.export_code,
            "payment_conditions": inv.payment_conditions, "related_type": inv.related_type,
            "related_uuids": inv.related_uuids or [], "global_info": inv.global_info, "payment_data": inv.payment_data,
            "notes": inv.notes, "discount": m2(inv.discount), "total_transferred": m2(inv.total_transferred),
            "total_withheld": m2(inv.total_withheld), "amount_paid": m2(inv.amount_paid), "preflight": inv.preflight,
            "snapshot": inv.snapshot, "issued_at": s(inv.issued_at), "pac_error_code": inv.pac_error_code,
            "pac_error_message": inv.pac_error_message, "cancel_reason": inv.cancel_reason,
            "cancel_substitute_uuid": inv.cancel_substitute_uuid, "cancel_requested_at": s(inv.cancel_requested_at),
            "cancel_message": inv.cancel_message, "public_token": inv.public_token,
            "editable": inv.status in EDITABLE, "allowed_transitions": sorted(TRANSITIONS.get(inv.status, [])),
            "has_xml": bool(inv.xml_key), "has_pdf": bool(inv.pdf_key), "has_cancel_ack": bool(inv.cancel_ack_key),
            "items": [item_out(i) for i in inv.items],
        })
    return out
