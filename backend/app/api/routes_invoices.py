"""Comprobantes: borradores, preflight, timbrado idempotente, cancelación, pagos y entrega."""
from __future__ import annotations

import uuid as uuidlib
from datetime import date, datetime, time, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_db
from ..fiscal.rfc import normalize_rfc
from ..models import AuditLog, Customer, Invoice, InvoiceItem, InvoiceStatus as S, PaymentAllocation, User
from ..services import audit
from ..services import invoices as svc
from ..services.queue import dispatch_cancel_check, dispatch_email
from ..services.serializers import invoice_out, m2
from ..services.storage import get_storage
from .deps import ADMIN, EMITTERS, READERS, client_ip, require
from .schemas import CancelIn, EmailIn, InvoiceIn, PaymentIn, StampIn

router = APIRouter(prefix="/invoices", tags=["facturas"])


async def _get(db: AsyncSession, inv_id: int) -> Invoice:
    inv = await db.get(Invoice, inv_id)
    if not inv:
        raise HTTPException(404, "Comprobante no encontrado")
    return inv


async def _upsert_customer(db: AsyncSession, body: InvoiceIn) -> int | None:
    rfc = normalize_rfc(body.receiver_rfc)
    if rfc in ("XAXX010101000", "XEXX010101000"):
        return body.customer_id
    c = await db.get(Customer, body.customer_id) if body.customer_id else None
    if c is None:
        c = (await db.execute(select(Customer).where(Customer.rfc == rfc))).scalars().first()
    if c is None:
        c = Customer(rfc=rfc)
        db.add(c)
    c.rfc, c.legal_name = rfc, " ".join(body.receiver_name.upper().split())
    c.zip_code, c.tax_regime, c.cfdi_use = body.receiver_zip, body.receiver_regime, body.cfdi_use
    if body.receiver_email:
        c.email = body.receiver_email
    c.is_active = True
    await db.flush()
    return c.id


@router.get("")
async def list_invoices(
    status: str | None = None, cfdi_type: str | None = None, q: str | None = None,
    date_from: date | None = None, date_to: date | None = None, origin: str | None = None,
    page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
    _: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db),
):
    stmt = select(Invoice)
    if status:
        stmt = stmt.where(Invoice.status.in_(status.split(",")))
    if cfdi_type:
        stmt = stmt.where(Invoice.cfdi_type.in_(cfdi_type.split(",")))
    if origin:
        stmt = stmt.where(Invoice.origin == origin)
    if q:
        like = f"%{q.strip()}%"
        conds = [Invoice.receiver_rfc.ilike(like), Invoice.receiver_name.ilike(like), Invoice.uuid.ilike(like)]
        if q.strip().isdigit():
            conds.append(Invoice.folio == int(q.strip()))
        stmt = stmt.where(or_(*conds))
    tz = ZoneInfo(settings.TIMEZONE)
    if date_from:
        stmt = stmt.where(Invoice.created_at >= datetime.combine(date_from, time.min, tz).astimezone(timezone.utc))
    if date_to:
        stmt = stmt.where(Invoice.created_at <= datetime.combine(date_to, time.max, tz).astimezone(timezone.utc))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar()
    rows = (await db.execute(stmt.order_by(Invoice.created_at.desc(), Invoice.id.desc())
                             .offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return {"items": [invoice_out(i) for i in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/preflight")
async def preflight_payload(body: InvoiceIn, _: User = Depends(require(*EMITTERS)), db: AsyncSession = Depends(get_db)):
    data = body.model_dump()
    data["receiver_rfc"] = normalize_rfc(data["receiver_rfc"])
    data["receiver_name"] = " ".join(data["receiver_name"].upper().split())
    return await svc.preflight(db, data)


@router.post("", status_code=201)
async def create_invoice(body: InvoiceIn, request: Request, user: User = Depends(require(*EMITTERS)),
                         db: AsyncSession = Depends(get_db)):
    if body.save_customer:
        body.customer_id = await _upsert_customer(db, body)
    inv = Invoice(status=S.DRAFT.value, origin="panel", public_token=svc.new_public_token(), created_by=user.id, items=[])
    svc.apply_payload(inv, body)
    db.add(inv)
    await db.flush()
    await audit.record(db, "INVOICE_CREATED", user=user, ip=client_ip(request), entity_type="invoice", entity_id=inv.id,
                       payload={"type": inv.cfdi_type, "rfc": inv.receiver_rfc, "total": inv.total})
    await db.commit()
    await db.refresh(inv)
    return invoice_out(inv, detail=True)


@router.get("/{inv_id}")
async def get_invoice(inv_id: int, _: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db)):
    return invoice_out(await _get(db, inv_id), detail=True)


@router.get("/{inv_id}/status")
async def invoice_status(inv_id: int, _: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db)):
    inv = await _get(db, inv_id)
    return {"id": inv.id, "status": inv.status, "uuid": inv.uuid, "pac_error_code": inv.pac_error_code,
            "pac_error_message": inv.pac_error_message, "cancel_message": inv.cancel_message}


@router.put("/{inv_id}")
async def update_invoice(inv_id: int, body: InvoiceIn, request: Request, user: User = Depends(require(*EMITTERS)),
                         db: AsyncSession = Depends(get_db)):
    inv = await _get(db, inv_id)
    if inv.cfdi_type == "P":
        raise HTTPException(409, "Los CFDI de pago se regeneran desde la factura relacionada")
    if body.save_customer:
        body.customer_id = await _upsert_customer(db, body)
    svc.apply_payload(inv, body)
    await audit.record(db, "INVOICE_UPDATED", user=user, ip=client_ip(request), entity_type="invoice", entity_id=inv.id,
                       payload={"total": inv.total})
    await db.commit()
    await db.refresh(inv)
    return invoice_out(inv, detail=True)


@router.delete("/{inv_id}")
async def delete_invoice(inv_id: int, request: Request, user: User = Depends(require(*EMITTERS)),
                         db: AsyncSession = Depends(get_db)):
    inv = await _get(db, inv_id)
    if inv.status not in (S.DRAFT.value, S.VALIDATED.value, S.REJECTED.value) or inv.folio is not None:
        raise HTTPException(409, "Solo se eliminan borradores sin folio asignado. Los rechazados con folio quedan como evidencia.")
    await audit.record(db, "INVOICE_DELETED", user=user, ip=client_ip(request), entity_type="invoice", entity_id=inv.id,
                       payload={"rfc": inv.receiver_rfc, "total": inv.total})
    await db.delete(inv)
    await db.commit()
    return {"ok": True}


@router.post("/{inv_id}/validate")
async def validate_invoice(inv_id: int, request: Request, user: User = Depends(require(*EMITTERS)),
                           db: AsyncSession = Depends(get_db)):
    inv = await _get(db, inv_id)
    result = await svc.validate(db, inv, user, client_ip(request))
    return {"preflight": result, "invoice": invoice_out(inv, detail=True)}


@router.post("/{inv_id}/back-to-draft")
async def back_to_draft(inv_id: int, user: User = Depends(require(*EMITTERS)), db: AsyncSession = Depends(get_db)):
    inv = await _get(db, inv_id)
    from ..fiscal.state_machine import transition

    transition(inv, S.DRAFT.value)
    await db.commit()
    return invoice_out(inv, detail=True)


@router.post("/{inv_id}/stamp", status_code=202)
async def stamp_invoice(inv_id: int, request: Request, body: StampIn | None = None,
                        idempotency_key: str = Header(..., alias="Idempotency-Key"),
                        user: User = Depends(require(*EMITTERS)), db: AsyncSession = Depends(get_db)):
    try:
        if uuidlib.UUID(idempotency_key).version != 4:
            raise ValueError
    except ValueError:
        raise HTTPException(400, "Idempotency-Key debe ser un UUIDv4")
    inv = await _get(db, inv_id)
    res = await svc.request_stamp(db, inv, idempotency_key.lower(), user, client_ip(request),
                                  bool(body and body.confirm_warnings))
    return res


@router.post("/{inv_id}/cancel", status_code=202)
async def cancel_invoice(inv_id: int, body: CancelIn, request: Request, user: User = Depends(require(*ADMIN)),
                         db: AsyncSession = Depends(get_db)):
    inv = await _get(db, inv_id)
    await svc.request_cancel(db, inv, body.reason, body.substitute_uuid, user, client_ip(request))
    return invoice_out(inv, detail=True)


@router.post("/{inv_id}/cancel/check", status_code=202)
async def cancel_check(inv_id: int, _: User = Depends(require(*ADMIN)), db: AsyncSession = Depends(get_db)):
    inv = await _get(db, inv_id)
    if inv.status != S.CANCEL_PENDING.value:
        raise HTTPException(409, "El comprobante no tiene una cancelación en proceso")
    dispatch_cancel_check(inv.id, attempt=svc.MAX_CANCEL_CHECKS)  # consulta única, sin reprogramar
    return {"ok": True}


def _clone_items(src: Invoice) -> list[InvoiceItem]:
    return [InvoiceItem(position=i.position, product_id=i.product_id, sku=i.sku, sat_product_code=i.sat_product_code,
                        sat_unit_code=i.sat_unit_code, unit_name=i.unit_name, description=i.description,
                        quantity=i.quantity, unit_price=i.unit_price, discount=i.discount, tax_object=i.tax_object,
                        iva_rate=i.iva_rate, ieps_rate=i.ieps_rate, isr_withholding_rate=i.isr_withholding_rate,
                        iva_withholding_rate=i.iva_withholding_rate, amount=i.amount) for i in src.items]


async def _derive(db, src: Invoice, user, ip, *, kind: str) -> Invoice:
    inv = Invoice(
        cfdi_type="E" if kind == "credit" else src.cfdi_type, status=S.DRAFT.value, origin="panel",
        customer_id=src.customer_id, receiver_rfc=src.receiver_rfc, receiver_name=src.receiver_name,
        receiver_zip=src.receiver_zip, receiver_regime=src.receiver_regime,
        cfdi_use="G02" if kind == "credit" else src.cfdi_use, receiver_email=src.receiver_email,
        payment_form=src.payment_form if src.payment_form != "99" else "03",
        payment_method="PUE" if kind == "credit" else src.payment_method, currency=src.currency,
        exchange_rate=src.exchange_rate, payment_conditions=src.payment_conditions, global_info=src.global_info,
        public_token=svc.new_public_token(), created_by=user.id, items=_clone_items(src),
    )
    if kind == "substitute":
        inv.related_type, inv.related_uuids = "04", [src.uuid]
        inv.notes = f"Sustituye al CFDI {src.uuid}"
    elif kind == "credit":
        inv.related_type, inv.related_uuids = "01", [src.uuid]
        inv.notes = f"Nota de crédito de {src.series or ''}{src.folio or ''} ({src.uuid})"
        for it in inv.items:
            it.sat_product_code, it.sat_unit_code, it.unit_name = "84111506", "ACT", "Actividad"
            it.description = f"Devolución / bonificación: {it.description}"[:1000]
    if kind != "credit":
        inv.payment_method = src.payment_method
        if src.payment_method == "PPD":
            inv.payment_form = "99"
    svc.recompute(inv)
    db.add(inv)
    await db.flush()
    await audit.record(db, f"INVOICE_{kind.upper()}", user=user, ip=ip, entity_type="invoice", entity_id=inv.id,
                       payload={"source": src.id, "source_uuid": src.uuid})
    await db.commit()
    await db.refresh(inv)
    return inv


@router.post("/{inv_id}/substitute", status_code=201)
async def substitute(inv_id: int, request: Request, user: User = Depends(require(*EMITTERS)), db: AsyncSession = Depends(get_db)):
    src = await _get(db, inv_id)
    if src.status != S.STAMPED.value or src.cfdi_type == "P":
        raise HTTPException(409, "Solo se sustituyen facturas timbradas vigentes")
    return invoice_out(await _derive(db, src, user, client_ip(request), kind="substitute"), detail=True)


@router.post("/{inv_id}/credit-note", status_code=201)
async def credit_note(inv_id: int, request: Request, user: User = Depends(require(*EMITTERS)), db: AsyncSession = Depends(get_db)):
    src = await _get(db, inv_id)
    if src.status != S.STAMPED.value or src.cfdi_type != "I":
        raise HTTPException(409, "Las notas de crédito se emiten sobre facturas de ingreso timbradas")
    return invoice_out(await _derive(db, src, user, client_ip(request), kind="credit"), detail=True)


@router.post("/{inv_id}/duplicate", status_code=201)
async def duplicate(inv_id: int, request: Request, user: User = Depends(require(*EMITTERS)), db: AsyncSession = Depends(get_db)):
    src = await _get(db, inv_id)
    if src.cfdi_type == "P":
        raise HTTPException(409, "Los CFDI de pago no se duplican")
    inv = await _derive(db, src, user, client_ip(request), kind="duplicate")
    return invoice_out(inv, detail=True)


@router.get("/{inv_id}/payments")
async def list_payments(inv_id: int, _: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(PaymentAllocation, Invoice).join(Invoice, Invoice.id == PaymentAllocation.payment_invoice_id)
                             .where(PaymentAllocation.related_invoice_id == inv_id).order_by(PaymentAllocation.id))).all()
    return [{"payment_invoice_id": inv.id, "status": inv.status, "uuid": inv.uuid, "installment": a.installment,
             "previous_balance": m2(a.previous_balance), "amount_paid": m2(a.amount_paid),
             "remaining_balance": m2(a.remaining_balance), "payment_date": (inv.payment_data or {}).get("payment_date"),
             "payment_form": (inv.payment_data or {}).get("payment_form")} for a, inv in rows]


@router.post("/{inv_id}/payments", status_code=201)
async def register_payment(inv_id: int, body: PaymentIn, request: Request, user: User = Depends(require(*EMITTERS)),
                           db: AsyncSession = Depends(get_db)):
    related = await _get(db, inv_id)
    inv = await svc.create_payment(db, related, payment_date=body.payment_date, payment_form=body.payment_form,
                                   amount=body.amount, operation_number=body.operation_number, user=user,
                                   ip=client_ip(request))
    return invoice_out(inv, detail=True)


@router.get("/{inv_id}/files")
async def file_links(inv_id: int, request: Request, user: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db)):
    inv = await _get(db, inv_id)
    if not inv.xml_key:
        raise HTTPException(409, "El comprobante aún no tiene archivos timbrados")
    st = get_storage()
    name = f"{inv.series or ''}{inv.folio or ''}_{inv.uuid}"
    out = {"xml_url": st.signed_url(inv.xml_key, f"{name}.xml", ""), "pdf_url": st.signed_url(inv.pdf_key, f"{name}.pdf", ""),
           "ack_url": st.signed_url(inv.cancel_ack_key, f"{inv.uuid}_acuse.xml", "") if inv.cancel_ack_key else None,
           "portal_url": f"{settings.PUBLIC_BASE_URL}/c/{inv.public_token}",
           "expires_in": min(settings.SIGNED_URL_TTL_SECONDS, 600)}
    await audit.record(db, "DOWNLOAD_LINK", user=user, ip=client_ip(request), entity_type="invoice", entity_id=inv.id)
    await db.commit()
    return out


@router.post("/{inv_id}/send-email", status_code=202)
async def send_email(inv_id: int, body: EmailIn, user: User = Depends(require(*EMITTERS)), db: AsyncSession = Depends(get_db)):
    inv = await _get(db, inv_id)
    if not inv.uuid:
        raise HTTPException(409, "Solo se envían comprobantes timbrados")
    dispatch_email(inv.id, str(body.to))
    return {"ok": True, "to": str(body.to)}


@router.get("/{inv_id}/events")
async def invoice_events(inv_id: int, _: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AuditLog).where(AuditLog.entity_type == "invoice", AuditLog.entity_id == str(inv_id))
                             .order_by(AuditLog.id))).scalars().all()
    return [{"id": r.id, "ts": r.ts, "action": r.action, "user_email": r.user_email, "payload": r.payload,
             "payload_hash": r.payload_hash} for r in rows]
