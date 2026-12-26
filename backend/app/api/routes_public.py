"""Autoservicio: tickets facturables por el cliente (enlace/QR) y portal público de descarga."""
from __future__ import annotations

import secrets
import uuid as uuidlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_db
from ..fiscal import catalogs as cat
from ..fiscal.calculator import compute_totals, q2
from ..fiscal.rfc import normalize_rfc
from ..models import Customer, IdempotencyKey, Invoice, InvoiceItem, InvoiceStatus as S, Product, SelfServiceTicket, User
from ..services import audit
from ..services import invoices as svc
from ..services.serializers import m2, s
from ..services.storage import get_storage
from .deps import EMITTERS, client_ip, public_limiter, require
from .schemas import PublicReceiverIn, TicketIn, TicketLookupIn

staff = APIRouter(prefix="/selfservice", tags=["autoservicio"])
public = APIRouter(prefix="/public", tags=["público"], dependencies=[Depends(public_limiter)])
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def ticket_url(t: SelfServiceTicket) -> str:
    return f"{settings.PUBLIC_BASE_URL}/autofactura/{t.token}"


def ticket_out(t: SelfServiceTicket, invoice: Invoice | None = None, staff_view: bool = False) -> dict:
    status = t.status
    if status == "OPEN" and t.expires_at < datetime.now(timezone.utc):
        status = "EXPIRED"
    out = {
        "code": t.code, "reference": t.reference, "total": m2(t.total), "payment_form": t.payment_form,
        "payment_form_label": cat.FORMAS_PAGO.get(t.payment_form), "status": status, "expires_at": s(t.expires_at),
        "created_at": s(t.created_at),
        "items": [{"description": i["description"], "quantity": i["quantity"], "unit_price": i["unit_price"],
                   "amount": i.get("amount")} for i in t.items],
        "invoice": None,
    }
    if invoice:
        out["invoice"] = {"status": invoice.status, "public_token": invoice.public_token, "uuid": invoice.uuid,
                          "pac_error_message": invoice.pac_error_message,
                          "preflight": invoice.preflight if invoice.status in (S.DRAFT.value, S.REJECTED.value) else None,
                          "receiver": {"rfc": invoice.receiver_rfc, "legal_name": invoice.receiver_name,
                                       "zip_code": invoice.receiver_zip, "tax_regime": invoice.receiver_regime,
                                       "cfdi_use": invoice.cfdi_use, "email": invoice.receiver_email}}
    if staff_view:
        out.update({"id": t.id, "token": t.token, "url": ticket_url(t), "invoice_id": t.invoice_id})
    return out


# ------------------------------------------------------------------ Staff
@staff.get("/tickets")
async def list_tickets(_: User = Depends(require(*EMITTERS)), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(SelfServiceTicket).order_by(SelfServiceTicket.id.desc()).limit(200))).scalars().all()
    return [ticket_out(t, staff_view=True) for t in rows]


@staff.post("/tickets", status_code=201)
async def create_ticket(body: TicketIn, request: Request, user: User = Depends(require(*EMITTERS)),
                        db: AsyncSession = Depends(get_db)):
    items = []
    for it in body.items:
        p = await db.get(Product, it.product_id)
        if not p or not p.is_active:
            raise HTTPException(422, f"Producto {it.product_id} no disponible")
        price = it.unit_price if it.unit_price is not None else p.unit_price
        items.append({
            "product_id": p.id, "sku": p.sku, "description": p.description, "sat_product_code": p.sat_product_code,
            "sat_unit_code": p.sat_unit_code, "unit_name": p.unit_name, "quantity": f"{it.quantity}",
            "unit_price": f"{price}", "discount": "0", "tax_object": p.tax_object, "iva_rate": p.iva_rate,
            "ieps_rate": None if p.ieps_rate is None else f"{p.ieps_rate}",
        })
    totals = compute_totals(items)
    for i, r in zip(items, totals.items):
        i["amount"] = f"{r.amount:.2f}"
    t = SelfServiceTicket(
        code="".join(secrets.choice(ALPHABET) for _ in range(8)), token=secrets.token_urlsafe(24),
        reference=body.reference, items=items, total=totals.total, payment_form=body.payment_form,
        expires_at=datetime.now(timezone.utc) + timedelta(days=body.expires_days or settings.SELF_SERVICE_TICKET_DAYS),
        created_by=user.id,
    )
    db.add(t)
    await db.flush()
    await audit.record(db, "TICKET_CREATED", user=user, ip=client_ip(request), entity_type="ticket", entity_id=t.id,
                       payload={"code": t.code, "total": t.total})
    await db.commit()
    return ticket_out(t, staff_view=True)


@staff.post("/tickets/{tid}/void")
async def void_ticket(tid: int, request: Request, user: User = Depends(require(*EMITTERS)), db: AsyncSession = Depends(get_db)):
    t = await db.get(SelfServiceTicket, tid)
    if not t:
        raise HTTPException(404, "Ticket no encontrado")
    if t.status == "INVOICED":
        raise HTTPException(409, "El ticket ya fue facturado")
    t.status = "VOID"
    await audit.record(db, "TICKET_VOID", user=user, ip=client_ip(request), entity_type="ticket", entity_id=t.id)
    await db.commit()
    return ticket_out(t, staff_view=True)


# ------------------------------------------------------------------ Público
async def _ticket(db, token: str) -> SelfServiceTicket:
    t = (await db.execute(select(SelfServiceTicket).where(SelfServiceTicket.token == token))).scalar_one_or_none()
    if not t:
        raise HTTPException(404, "Ticket no encontrado")
    return t


@public.get("/company")
async def public_company(db: AsyncSession = Depends(get_db)):
    c = await svc.get_company(db)
    if not c:
        return {"name": settings.APP_NAME, "legal_name": None, "rfc": None}
    return {"name": c.trade_name or c.legal_name, "legal_name": c.legal_name, "rfc": c.rfc, "email": c.email,
            "phone": c.phone}


@public.post("/tickets/lookup")
async def lookup_ticket(body: TicketLookupIn, db: AsyncSession = Depends(get_db)):
    t = (await db.execute(select(SelfServiceTicket).where(SelfServiceTicket.code == body.code.strip().upper()))).scalar_one_or_none()
    if not t or q2(t.total) != q2(body.total):
        raise HTTPException(404, "No encontramos un ticket con ese código y total. Revisa los datos de tu ticket.")
    return {"token": t.token}


@public.get("/tickets/{token}")
async def get_ticket(token: str, db: AsyncSession = Depends(get_db)):
    t = await _ticket(db, token)
    inv = await db.get(Invoice, t.invoice_id) if t.invoice_id else None
    return ticket_out(t, inv)


def _receiver_data(t: SelfServiceTicket, r: PublicReceiverIn) -> dict:
    return {
        "cfdi_type": "I", "receiver_rfc": normalize_rfc(r.rfc), "receiver_name": " ".join(r.legal_name.upper().split()),
        "receiver_zip": r.zip_code.strip(), "receiver_regime": r.tax_regime, "cfdi_use": r.cfdi_use,
        "payment_form": t.payment_form, "payment_method": "PUE", "currency": "MXN", "related_uuids": [],
        "items": t.items,
    }


def _check_open(t: SelfServiceTicket) -> None:
    if t.status == "VOID":
        raise HTTPException(410, "Este ticket fue cancelado por el comercio.")
    if t.status != "INVOICED" and t.expires_at < datetime.now(timezone.utc):
        raise HTTPException(410, "El plazo para facturar este ticket terminó. Contacta al comercio.")


@public.post("/tickets/{token}/preflight")
async def ticket_preflight(token: str, body: PublicReceiverIn, db: AsyncSession = Depends(get_db)):
    t = await _ticket(db, token)
    _check_open(t)
    return await svc.preflight(db, _receiver_data(t, body))


@public.post("/tickets/{token}/invoice", status_code=202)
async def ticket_invoice(token: str, body: PublicReceiverIn, request: Request, confirm_warnings: bool = False,
                         idempotency_key: str = Header(..., alias="Idempotency-Key"), db: AsyncSession = Depends(get_db)):
    try:
        uuidlib.UUID(idempotency_key)
    except ValueError:
        raise HTTPException(400, "Idempotency-Key inválida")
    t = await _ticket(db, token)
    _check_open(t)
    ip = client_ip(request)
    inv = await db.get(Invoice, t.invoice_id) if t.invoice_id else None
    if inv and inv.status not in (S.DRAFT.value, S.VALIDATED.value, S.REJECTED.value):
        return {"public_token": inv.public_token, "status": inv.status}
    if await db.get(IdempotencyKey, idempotency_key.lower()):
        return {"public_token": inv.public_token if inv else None, "status": inv.status if inv else None, "replayed": True}

    data = _receiver_data(t, body)
    if inv is None:
        inv = Invoice(status=S.DRAFT.value, origin="autoservicio", public_token=svc.new_public_token(), items=[])
        db.add(inv)
    elif inv.status != S.DRAFT.value:
        from ..fiscal.state_machine import transition

        transition(inv, S.DRAFT.value)
    inv.cfdi_type = "I"
    for k in ("receiver_rfc", "receiver_name", "receiver_zip", "receiver_regime", "cfdi_use", "payment_form",
              "payment_method", "currency"):
        setattr(inv, k, data[k])
    inv.receiver_email = body.email
    inv.notes = f"Autoservicio ticket {t.code}" + (f" ({t.reference})" if t.reference else "")
    inv.items.clear()
    for pos, i in enumerate(t.items):
        inv.items.append(InvoiceItem(
            position=pos, product_id=i.get("product_id"), sku=i.get("sku"), sat_product_code=i["sat_product_code"],
            sat_unit_code=i["sat_unit_code"], unit_name=i.get("unit_name"), description=i["description"],
            quantity=Decimal(i["quantity"]), unit_price=Decimal(i["unit_price"]), discount=Decimal(i.get("discount") or "0"),
            tax_object=i.get("tax_object", "02"), iva_rate=i.get("iva_rate"),
            ieps_rate=Decimal(i["ieps_rate"]) if i.get("ieps_rate") else None))
    svc.recompute(inv)
    # Cliente frecuente: se guarda/actualiza su ficha
    if data["receiver_rfc"] not in ("XAXX010101000", "XEXX010101000"):
        c = (await db.execute(select(Customer).where(Customer.rfc == data["receiver_rfc"]))).scalars().first()
        if not c:
            c = Customer(rfc=data["receiver_rfc"])
            db.add(c)
        c.legal_name, c.zip_code, c.tax_regime, c.cfdi_use = data["receiver_name"], data["receiver_zip"], data["receiver_regime"], data["cfdi_use"]
        c.email = body.email or c.email
        await db.flush()
        inv.customer_id = c.id
    await db.flush()
    t.invoice_id = inv.id
    await audit.record(db, "SELF_SERVICE_SUBMIT", ip=ip, entity_type="invoice", entity_id=inv.id,
                       payload={"ticket": t.code, "rfc": inv.receiver_rfc})
    await db.commit()

    result = await svc.validate(db, inv, None, ip)
    if result["status"] == "red":
        raise HTTPException(422, {"message": "Revisa tus datos fiscales", "preflight": result})
    try:
        await svc.request_stamp(db, inv, idempotency_key.lower(), None, ip, confirm_warnings=True)
    except svc.BusinessError as e:
        raise HTTPException(e.status, {"message": e.message, **e.extra})
    return {"public_token": inv.public_token, "status": inv.status, "preflight": result}


@public.get("/invoices/{public_token}")
async def public_invoice(public_token: str, db: AsyncSession = Depends(get_db)):
    inv = (await db.execute(select(Invoice).where(Invoice.public_token == public_token))).scalar_one_or_none()
    if not inv:
        raise HTTPException(404, "Comprobante no encontrado")
    snap = inv.snapshot or {}
    return {
        "status": inv.status, "uuid": inv.uuid, "series": inv.series, "folio": inv.folio, "cfdi_type": inv.cfdi_type,
        "receiver_rfc": inv.receiver_rfc, "receiver_name": inv.receiver_name, "total": m2(inv.total),
        "issuer": snap.get("emisor", {}).get("trade_name") or snap.get("emisor", {}).get("nombre"),
        "issued_at": snap.get("cfdi", {}).get("fecha"), "pac_error_message": inv.pac_error_message,
        "items": [{"description": c["descripcion"], "quantity": c["cantidad"], "amount": c["importe"]}
                  for c in snap.get("conceptos", [])],
        "totals": snap.get("totales"),
    }


@public.post("/invoices/{public_token}/links")
async def public_links(public_token: str, request: Request, db: AsyncSession = Depends(get_db)):
    inv = (await db.execute(select(Invoice).where(Invoice.public_token == public_token))).scalar_one_or_none()
    if not inv or not inv.xml_key:
        raise HTTPException(404, "Comprobante no disponible")
    st = get_storage()
    await audit.record(db, "PUBLIC_DOWNLOAD", ip=client_ip(request), entity_type="invoice", entity_id=inv.id)
    await db.commit()
    return {"xml_url": st.signed_url(inv.xml_key, f"{inv.uuid}.xml", ""),
            "pdf_url": st.signed_url(inv.pdf_key, f"{inv.uuid}.pdf", ""),
            "expires_in": min(settings.SIGNED_URL_TTL_SECONDS, 600)}
