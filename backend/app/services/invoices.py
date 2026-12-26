"""Flujo del comprobante: preflight → VALIDATED → STAMPING_PENDING → STAMPED/REJECTED → cancelación."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import db as dbmod
from ..config import settings
from ..fiscal import catalogs as cat
from ..fiscal.calculator import D, compute_totals, fmt_qty, q2
from ..fiscal.cfdi_xml import build_cfdi, certificate_number, load_certificate, load_private_key, parse_tfd, seal_cfdi, tfd_cadena
from ..fiscal.numero_letras import importe_con_letra
from ..fiscal.pdf import render_pdf
from ..fiscal.preflight import PreflightContext, run_preflight
from ..fiscal.rfc import normalize_rfc
from ..fiscal.state_machine import EDITABLE, TransitionError, transition
from ..models import (
    CompanyProfile,
    IdempotencyKey,
    Invoice,
    InvoiceItem,
    InvoiceStatus as S,
    PaymentAllocation,
    SatPostalCode,
    SelfServiceTicket,
)
from ..pac import get_pac
from ..security.crypto import open_csd
from . import audit
from .queue import dispatch_cancel, dispatch_cancel_check, dispatch_email, dispatch_stamp
from .storage import get_storage

log = logging.getLogger("fulvera.invoices")
MAX_STAMP_ATTEMPTS = 5
MAX_CANCEL_CHECKS = 40


class BusinessError(Exception):
    def __init__(self, message: str, status: int = 409, extra: dict | None = None):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra or {}


async def get_company(db: AsyncSession, lock: bool = False) -> CompanyProfile | None:
    q = select(CompanyProfile).where(CompanyProfile.id == 1)
    if lock:
        q = q.with_for_update()
    return (await db.execute(q)).scalar_one_or_none()


def new_public_token() -> str:
    return secrets.token_urlsafe(24)


# ----------------------------------------------------------------------------- Datos / preflight
def invoice_data(inv: Invoice) -> dict:
    return {
        "cfdi_type": inv.cfdi_type, "receiver_rfc": inv.receiver_rfc, "receiver_name": inv.receiver_name,
        "receiver_zip": inv.receiver_zip, "receiver_regime": inv.receiver_regime, "cfdi_use": inv.cfdi_use,
        "payment_form": inv.payment_form, "payment_method": inv.payment_method, "currency": inv.currency,
        "exchange_rate": inv.exchange_rate, "related_type": inv.related_type, "related_uuids": inv.related_uuids or [],
        "global_info": inv.global_info, "payment_data": inv.payment_data,
        "items": [
            {"description": i.description, "sat_product_code": i.sat_product_code, "sat_unit_code": i.sat_unit_code,
             "quantity": i.quantity, "unit_price": i.unit_price, "discount": i.discount, "tax_object": i.tax_object,
             "iva_rate": i.iva_rate, "ieps_rate": i.ieps_rate, "isr_withholding_rate": i.isr_withholding_rate,
             "iva_withholding_rate": i.iva_withholding_rate}
            for i in inv.items
        ],
    }


async def preflight(db: AsyncSession, data: dict) -> dict:
    company = await get_company(db)
    count = (await db.execute(select(func.count()).select_from(SatPostalCode))).scalar() or 0
    zip_exists = None
    if count and data.get("receiver_zip"):
        zip_exists = (await db.get(SatPostalCode, data["receiver_zip"])) is not None
    related_ok = {}
    if data.get("related_uuids"):
        rows = (await db.execute(select(Invoice.uuid, Invoice.status).where(
            Invoice.uuid.in_([u.upper() for u in data["related_uuids"]])))).all()
        related_ok = {u: "UNKNOWN" for u in (x.upper() for x in data["related_uuids"])}
        related_ok.update({u: st for u, st in rows})
        related_ok = {k: (None if v == "UNKNOWN" else v) for k, v in related_ok.items()}
    ctx = PreflightContext(company=company, postal_catalog_loaded=count > 1000, receiver_zip_exists=zip_exists,
                           related_ok=related_ok)
    return run_preflight(data, ctx)


def recompute(inv: Invoice) -> None:
    if inv.cfdi_type == "P":
        inv.subtotal = inv.discount = inv.total_transferred = inv.total_withheld = inv.total = Decimal("0")
        return
    try:
        t = compute_totals(invoice_data(inv)["items"])
    except (ValueError, TypeError):
        return
    for it, r in zip(inv.items, t.items):
        it.amount = r.amount
    inv.subtotal, inv.discount = t.subtotal, t.discount
    inv.total_transferred, inv.total_withheld, inv.total = t.total_transferred, t.total_withheld, t.total


def apply_payload(inv: Invoice, p) -> None:
    """Aplica un InvoiceIn (pydantic) sobre un borrador editable."""
    if inv.status not in EDITABLE:
        raise BusinessError("El comprobante está bloqueado y no puede modificarse.", 409)
    inv.cfdi_type = p.cfdi_type
    inv.customer_id = p.customer_id
    inv.receiver_rfc = normalize_rfc(p.receiver_rfc)
    inv.receiver_name = " ".join(p.receiver_name.upper().split())
    inv.receiver_zip = p.receiver_zip.strip()
    inv.receiver_regime = p.receiver_regime
    inv.cfdi_use = p.cfdi_use
    inv.receiver_email = p.receiver_email
    inv.payment_form = p.payment_form
    inv.payment_method = p.payment_method
    inv.currency = p.currency or "MXN"
    inv.exchange_rate = p.exchange_rate
    inv.payment_conditions = p.payment_conditions
    inv.related_type = p.related_type if p.related_uuids else None
    inv.related_uuids = [u.strip().upper() for u in p.related_uuids] if p.related_uuids else None
    inv.global_info = p.global_info.model_dump() if p.global_info else None
    inv.notes = p.notes
    inv.items.clear()
    for pos, it in enumerate(p.items):
        inv.items.append(InvoiceItem(
            position=pos, product_id=it.product_id, sku=it.sku or None, sat_product_code=it.sat_product_code.strip(),
            sat_unit_code=it.sat_unit_code.strip().upper(), unit_name=it.unit_name or cat.CLAVES_UNIDAD.get(it.sat_unit_code),
            description=" ".join(it.description.split()), quantity=it.quantity, unit_price=it.unit_price,
            discount=it.discount or Decimal("0"), tax_object=it.tax_object,
            iva_rate=it.iva_rate if it.tax_object == "02" else None,
            ieps_rate=it.ieps_rate if it.tax_object == "02" else None,
            isr_withholding_rate=it.isr_withholding_rate if it.tax_object == "02" else None,
            iva_withholding_rate=it.iva_withholding_rate if it.tax_object == "02" else None,
        ))
    if inv.status in (S.VALIDATED.value, S.REJECTED.value):
        transition(inv, S.DRAFT.value)
    inv.preflight = None
    recompute(inv)


async def validate(db: AsyncSession, inv: Invoice, user, ip) -> dict:
    if inv.status not in (S.DRAFT.value, S.REJECTED.value, S.VALIDATED.value):
        raise BusinessError("Solo se pueden validar borradores o comprobantes rechazados.")
    result = await preflight(db, invoice_data(inv))
    inv.preflight = result
    if result["status"] != "red" and inv.status != S.VALIDATED.value:
        transition(inv, S.VALIDATED.value)
    elif result["status"] == "red" and inv.status == S.VALIDATED.value:
        transition(inv, S.DRAFT.value)
    recompute(inv)
    await audit.record(db, "VALIDATE", user=user, ip=ip, entity_type="invoice", entity_id=inv.id,
                       payload={"result": result["status"], "issues": [i["code"] for i in result["issues"]]})
    await db.commit()
    return result


# ----------------------------------------------------------------------------- Timbrado
async def request_stamp(db: AsyncSession, inv: Invoice, key: str, user, ip, confirm_warnings: bool) -> dict:
    existing = await db.get(IdempotencyKey, key)
    if existing:
        if existing.invoice_id != inv.id:
            raise BusinessError("La Idempotency-Key ya fue usada para otro comprobante.", 422)
        return {**(existing.response or {}), "replayed": True, "status": inv.status}
    if inv.status in (S.STAMPING_PENDING.value, S.STAMPED.value):
        return {"invoice_id": inv.id, "status": inv.status, "replayed": True}
    if inv.status != S.VALIDATED.value:
        raise BusinessError("El comprobante debe estar VALIDADO (semáforo verde o ámbar) antes de timbrar.")
    # Re-verificación defensiva (catálogo o CSD pudieron cambiar)
    result = await preflight(db, invoice_data(inv))
    inv.preflight = result
    if result["status"] == "red":
        transition(inv, S.DRAFT.value)
        await db.commit()
        raise BusinessError("El preflight detectó errores bloqueantes.", 422, {"preflight": result})
    if result["status"] == "amber" and not confirm_warnings:
        await db.commit()
        raise BusinessError("Hay advertencias que requieren confirmación manual.", 428, {"preflight": result})

    company = await get_company(db, lock=True)
    if inv.folio is None:
        if inv.cfdi_type == "I":
            inv.series, inv.folio = company.series_income, company.next_folio_income
            company.next_folio_income += 1
        elif inv.cfdi_type == "E":
            inv.series, inv.folio = company.series_egress, company.next_folio_egress
            company.next_folio_egress += 1
        else:
            inv.series, inv.folio = company.series_payment, company.next_folio_payment
            company.next_folio_payment += 1
    transition(inv, S.STAMPING_PENDING.value)
    inv.pac_error_code = inv.pac_error_message = None
    inv.stamp_attempts = 0
    response = {"invoice_id": inv.id, "status": S.STAMPING_PENDING.value}
    db.add(IdempotencyKey(key=key, scope="stamp", invoice_id=inv.id, response=response))
    await audit.record(db, "STAMP_REQUEST", user=user, ip=ip, entity_type="invoice", entity_id=inv.id,
                       payload={"idempotency_key": key, "series": inv.series, "folio": inv.folio, "total": inv.total})
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return {"invoice_id": inv.id, "status": inv.status, "replayed": True}
    dispatch_stamp(inv.id)
    return response


async def _latest_key(db, invoice_id) -> str:
    k = (await db.execute(select(IdempotencyKey.key).where(IdempotencyKey.invoice_id == invoice_id)
                          .order_by(IdempotencyKey.created_at.desc()).limit(1))).scalar()
    return k or f"inv-{invoice_id}"


def _seal(inv: Invoice, company: CompanyProfile, fecha: datetime) -> bytes:
    """Descifra el CSD en memoria, sella y purga. Nunca persiste material descifrado."""
    with open_csd(company) as mat:
        cert = load_certificate(mat.cer)
        cert_b64 = base64.b64encode(bytes(mat.cer)).decode()
        pkey = load_private_key(mat.key, mat.password)
        try:
            root = build_cfdi(inv, company, cert_b64, certificate_number(cert), fecha)
            xml, _ = seal_cfdi(root, pkey)
        finally:
            del pkey
    return xml


async def process_stamp(invoice_id: int) -> None:
    async with dbmod.SessionLocal() as db:
        inv = await db.get(Invoice, invoice_id)
        if not inv or inv.status != S.STAMPING_PENDING.value:
            return
        company = await get_company(db)
        tz = ZoneInfo(settings.TIMEZONE)
        now = datetime.now(timezone.utc)
        if not inv.issued_at or now - inv.issued_at > timedelta(hours=70):
            inv.issued_at = (now - timedelta(seconds=10)).replace(microsecond=0)
        fecha = inv.issued_at.astimezone(tz).replace(tzinfo=None)
        inv.stamp_attempts = (inv.stamp_attempts or 0) + 1
        try:
            xml = await asyncio.to_thread(_seal, inv, company, fecha)
        except Exception as e:  # CSD inválido o error de construcción
            log.exception("Error al sellar")
            await _reject(db, inv, "SELLO", f"No fue posible sellar el comprobante: {e}")
            return
        key = await _latest_key(db, inv.id)
        result = await get_pac().stamp(xml, key)

        if result.ok:
            await _on_stamped(db, inv, company, result)
        elif result.transient and inv.stamp_attempts < MAX_STAMP_ATTEMPTS:
            inv.pac_error_code, inv.pac_error_message = result.error_code, f"Reintentando: {result.error_message}"
            await db.commit()
            dispatch_stamp(inv.id, delay=min(60, 2 ** inv.stamp_attempts))
        else:
            await _reject(db, inv, result.error_code or "PAC", result.error_message or "Rechazo del PAC")


async def _reject(db, inv, code, message):
    transition(inv, S.REJECTED.value)
    inv.pac_error_code, inv.pac_error_message = code, message
    await audit.record(db, "STAMP_REJECTED", entity_type="invoice", entity_id=inv.id,
                       payload={"code": code, "message": message})
    await db.commit()


async def _on_stamped(db, inv: Invoice, company, result) -> None:
    storage = get_storage()
    tfd = parse_tfd(result.xml)
    uuid = (result.uuid or tfd.get("UUID")).upper()
    when = inv.issued_at or datetime.now(timezone.utc)
    base_key = f"cfdi/{when:%Y/%m}/{uuid}"
    snapshot = build_snapshot(inv, company, tfd, uuid)
    pdf = await asyncio.to_thread(render_pdf, snapshot)
    await storage.put(f"{base_key}.xml", result.xml, "application/xml")
    await storage.put(f"{base_key}.pdf", pdf, "application/pdf")
    inv.uuid = uuid
    inv.stamped_at = datetime.now(timezone.utc)
    inv.xml_key, inv.pdf_key = f"{base_key}.xml", f"{base_key}.pdf"
    inv.snapshot = snapshot
    inv.pac_error_code = inv.pac_error_message = None
    transition(inv, S.STAMPED.value)
    if inv.cfdi_type == "P":
        allocs = (await db.execute(select(PaymentAllocation).where(PaymentAllocation.payment_invoice_id == inv.id))).scalars().all()
        for a in allocs:
            rel = await db.get(Invoice, a.related_invoice_id)
            rel.amount_paid = (rel.amount_paid or Decimal("0")) + a.amount_paid
    ticket = (await db.execute(select(SelfServiceTicket).where(SelfServiceTicket.invoice_id == inv.id))).scalar_one_or_none()
    if ticket:
        ticket.status = "INVOICED"
    await audit.record(db, "STAMP", entity_type="invoice", entity_id=inv.id, payload={
        "uuid": uuid, "series": inv.series, "folio": inv.folio, "total": inv.total, "type": inv.cfdi_type,
        "xml_sha256": hashlib.sha256(result.xml).hexdigest(), "pac": get_pac().name})
    await db.commit()
    if settings.AUTO_EMAIL_ON_STAMP and inv.receiver_email:
        dispatch_email(inv.id)


def _tax_lines(lines) -> list[dict]:
    return [t.as_dict() for t in lines]


def build_snapshot(inv: Invoice, company: CompanyProfile, tfd: dict, uuid: str) -> dict:
    """Congela todo lo necesario para auditoría histórica e impresión (independiente del catálogo)."""
    reg_e = cat.REGIMENES.get(company.tax_regime, ("",))[0]
    reg_r = cat.REGIMENES.get(inv.receiver_regime, ("",))[0]
    uso = cat.USOS_CFDI.get(inv.cfdi_use, ("",))[0]
    totals = compute_totals(invoice_data(inv)["items"]) if inv.cfdi_type != "P" else None
    conceptos = []
    if totals:
        for it, r in zip(inv.items, totals.items):
            conceptos.append({
                "clave_prod_serv": it.sat_product_code, "no_identificacion": it.sku, "cantidad": fmt_qty(it.quantity),
                "clave_unidad": it.sat_unit_code, "unidad": it.unit_name, "descripcion": it.description,
                "valor_unitario": fmt_qty(it.unit_price), "importe": f"{r.amount:.2f}", "descuento": f"{r.discount:.2f}",
                "objeto_imp": it.tax_object, "traslados": _tax_lines(r.transfers), "retenciones": _tax_lines(r.withholdings),
            })
    else:
        conceptos.append({"clave_prod_serv": "84111506", "no_identificacion": None, "cantidad": "1", "clave_unidad": "ACT",
                          "unidad": None, "descripcion": "Pago", "valor_unitario": "0", "importe": "0.00",
                          "descuento": "0.00", "objeto_imp": "01", "traslados": [], "retenciones": []})
    total = totals.total if totals else Decimal("0")
    return {
        "version": 1,
        "cfdi": {
            "type": inv.cfdi_type, "series": inv.series, "folio": inv.folio, "uuid": uuid, "fecha": tfd.get("Fecha"),
            "fecha_timbrado": tfd.get("FechaTimbrado"), "no_certificado": tfd.get("NoCertificado"),
            "no_certificado_sat": tfd.get("NoCertificadoSAT"), "rfc_prov_certif": tfd.get("RfcProvCertif"),
            "sello_cfd": tfd.get("SelloCFD") or tfd.get("Sello"), "sello_sat": tfd.get("SelloSAT"),
            "cadena_tfd": tfd_cadena(tfd), "lugar_expedicion": company.zip_code,
            "moneda": "XXX" if inv.cfdi_type == "P" else inv.currency,
            "tipo_cambio": None if inv.exchange_rate is None else str(inv.exchange_rate),
            "forma_pago": inv.payment_form, "forma_pago_desc": f"{inv.payment_form} - {cat.FORMAS_PAGO.get(inv.payment_form, '')}" if inv.payment_form else None,
            "metodo_pago": inv.payment_method, "metodo_pago_desc": f"{inv.payment_method} - {cat.METODOS_PAGO.get(inv.payment_method, '')}" if inv.payment_method else None,
            "condiciones": inv.payment_conditions, "exportacion": inv.export_code, "related_type": inv.related_type,
            "related_uuids": inv.related_uuids, "global_info": inv.global_info,
        },
        "emisor": {"rfc": company.rfc, "nombre": company.legal_name.upper(), "regimen": company.tax_regime,
                   "regimen_desc": reg_e, "trade_name": company.trade_name, "address": company.address,
                   "email": company.email, "phone": company.phone},
        "receptor": {"rfc": inv.receiver_rfc, "nombre": inv.receiver_name, "cp": inv.receiver_zip,
                     "regimen": inv.receiver_regime, "regimen_desc": reg_r, "uso": inv.cfdi_use, "uso_desc": uso},
        "conceptos": conceptos,
        "totales": {
            "subtotal": f"{totals.subtotal:.2f}" if totals else "0.00",
            "descuento": f"{totals.discount:.2f}" if totals else "0.00",
            "traslados": _tax_lines(totals.transfers) if totals else [],
            "retenciones": _tax_lines(totals.withholdings) if totals else [],
            "total_trasladados": f"{totals.total_transferred:.2f}" if totals else "0.00",
            "total_retenidos": f"{totals.total_withheld:.2f}" if totals else "0.00",
            "total": f"{total:.2f}",
            "total_letra": importe_con_letra(total, inv.currency if inv.cfdi_type != "P" else "MXN"),
        },
        "pago": inv.payment_data if inv.cfdi_type == "P" else None,
    }


# ----------------------------------------------------------------------------- Cancelación
async def request_cancel(db: AsyncSession, inv: Invoice, reason: str, substitute_uuid: str | None, user, ip) -> None:
    if inv.status != S.STAMPED.value:
        raise BusinessError("Solo se pueden cancelar comprobantes timbrados vigentes.")
    if reason not in cat.MOTIVOS_CANCELACION:
        raise BusinessError("Motivo de cancelación inválido.", 422)
    if reason == "01":
        if not substitute_uuid:
            raise BusinessError("El motivo 01 requiere el UUID del CFDI que sustituye.", 422)
        sub = (await db.execute(select(Invoice).where(Invoice.uuid == substitute_uuid.upper()))).scalar_one_or_none()
        if sub and (sub.status != S.STAMPED.value or inv.uuid not in (sub.related_uuids or []) or sub.related_type != "04"):
            raise BusinessError("El CFDI sustituto debe estar timbrado y relacionado con tipo 04 a este comprobante.", 422)
    elif substitute_uuid:
        substitute_uuid = None
    if inv.cfdi_type == "I":
        active_pay = (await db.execute(
            select(func.count()).select_from(PaymentAllocation).join(Invoice, Invoice.id == PaymentAllocation.payment_invoice_id)
            .where(PaymentAllocation.related_invoice_id == inv.id, Invoice.status.in_([S.STAMPED.value, S.CANCEL_PENDING.value]))
        )).scalar()
        if active_pay:
            raise BusinessError("Esta factura tiene complementos de pago vigentes: cancélalos primero.")
    transition(inv, S.CANCEL_PENDING.value)
    inv.cancel_reason = reason
    inv.cancel_substitute_uuid = substitute_uuid.upper() if substitute_uuid else None
    inv.cancel_requested_at = datetime.now(timezone.utc)
    inv.cancel_message = "Solicitud en proceso"
    await audit.record(db, "CANCEL", user=user, ip=ip, entity_type="invoice", entity_id=inv.id,
                       payload={"uuid": inv.uuid, "reason": reason, "substitute": inv.cancel_substitute_uuid, "phase": "request"})
    await db.commit()
    dispatch_cancel(inv.id)


async def process_cancel(invoice_id: int) -> None:
    async with dbmod.SessionLocal() as db:
        inv = await db.get(Invoice, invoice_id)
        if not inv or inv.status != S.CANCEL_PENDING.value:
            return
        company = await get_company(db)
        with open_csd(company) as mat:
            res = await get_pac().cancel(
                uuid=inv.uuid, rfc_emisor=company.rfc, rfc_receptor=inv.receiver_rfc, total=f"{inv.total:.2f}",
                reason=inv.cancel_reason, substitute_uuid=inv.cancel_substitute_uuid, cer=mat.cer, key=mat.key,
                password=mat.password)
        await _apply_cancel_result(db, inv, company, res, attempt=0)


async def check_cancel(invoice_id: int, attempt: int = 1) -> None:
    async with dbmod.SessionLocal() as db:
        inv = await db.get(Invoice, invoice_id)
        if not inv or inv.status != S.CANCEL_PENDING.value:
            return
        company = await get_company(db)
        res = await get_pac().cancel_status(uuid=inv.uuid, rfc_emisor=company.rfc, rfc_receptor=inv.receiver_rfc,
                                            total=f"{inv.total:.2f}")
        await _apply_cancel_result(db, inv, company, res, attempt=attempt)


async def _apply_cancel_result(db, inv, company, res, attempt: int) -> None:
    if res.status == "accepted":
        await finalize_cancel(db, inv, res.ack_xml, res.message)
    elif res.status == "rejected":
        transition(inv, S.STAMPED.value)
        inv.cancel_message = f"Cancelación rechazada: {res.message}"
        await audit.record(db, "CANCEL_REJECTED", entity_type="invoice", entity_id=inv.id,
                           payload={"uuid": inv.uuid, "message": res.message})
        await db.commit()
    else:
        inv.cancel_message = res.message
        if res.ack_xml:
            key = f"cfdi/acuses/{inv.uuid}-solicitud.xml"
            await get_storage().put(key, res.ack_xml, "application/xml")
        await db.commit()
        if attempt < MAX_CANCEL_CHECKS:
            delay = settings.SANDBOX_CANCEL_DELAY_SECONDS + 1 if get_pac().name == "sandbox" else min(3600, 60 * (attempt + 1))
            dispatch_cancel_check(inv.id, delay=delay, attempt=attempt + 1)


async def finalize_cancel(db, inv: Invoice, ack_xml: bytes | None, message: str | None) -> None:
    storage = get_storage()
    if ack_xml:
        inv.cancel_ack_key = f"cfdi/acuses/{inv.uuid}.xml"
        await storage.put(inv.cancel_ack_key, ack_xml, "application/xml")
    inv.cancelled_at = datetime.now(timezone.utc)
    inv.cancel_message = message or "Cancelado ante el SAT"
    transition(inv, S.CANCELLED.value)
    if inv.snapshot and inv.pdf_key:
        snap = dict(inv.snapshot)
        snap["cancelacion"] = {"fecha": inv.cancelled_at.astimezone(ZoneInfo(settings.TIMEZONE)).strftime("%Y-%m-%d %H:%M"),
                               "motivo": f"{inv.cancel_reason} - {cat.MOTIVOS_CANCELACION.get(inv.cancel_reason, '')}",
                               "sustituto": inv.cancel_substitute_uuid}
        pdf = await asyncio.to_thread(render_pdf, snap, True)
        await storage.put(inv.pdf_key, pdf, "application/pdf")
    if inv.cfdi_type == "P":
        allocs = (await db.execute(select(PaymentAllocation).where(PaymentAllocation.payment_invoice_id == inv.id))).scalars().all()
        for a in allocs:
            rel = await db.get(Invoice, a.related_invoice_id)
            rel.amount_paid = max(Decimal("0"), (rel.amount_paid or Decimal("0")) - a.amount_paid)
    await audit.record(db, "CANCEL", entity_type="invoice", entity_id=inv.id,
                       payload={"uuid": inv.uuid, "reason": inv.cancel_reason, "phase": "confirmed",
                                "ack_sha256": hashlib.sha256(ack_xml).hexdigest() if ack_xml else None})
    await db.commit()


# ----------------------------------------------------------------------------- Complemento de pago
async def create_payment(db: AsyncSession, related: Invoice, *, payment_date: datetime, payment_form: str,
                         amount: Decimal, operation_number: str | None, user, ip) -> Invoice:
    if related.cfdi_type != "I" or related.status != S.STAMPED.value or related.payment_method != "PPD":
        raise BusinessError("Solo se registran pagos de facturas de ingreso PPD timbradas y vigentes.")
    pending = (await db.execute(
        select(func.count()).select_from(PaymentAllocation).join(Invoice, Invoice.id == PaymentAllocation.payment_invoice_id)
        .where(PaymentAllocation.related_invoice_id == related.id,
               Invoice.status.in_([S.DRAFT.value, S.VALIDATED.value, S.STAMPING_PENDING.value, S.REJECTED.value]))
    )).scalar()
    if pending:
        raise BusinessError("Ya existe un complemento de pago en proceso para esta factura. Timbra o elimina ese borrador.")
    previous = q2(related.total - (related.amount_paid or Decimal("0")))
    amount = q2(D(amount))
    if amount <= 0 or amount > previous:
        raise BusinessError(f"El monto debe ser mayor a cero y no exceder el saldo insoluto (${previous:,.2f}).", 422)
    installment = (await db.execute(
        select(func.count()).select_from(PaymentAllocation).join(Invoice, Invoice.id == PaymentAllocation.payment_invoice_id)
        .where(PaymentAllocation.related_invoice_id == related.id, Invoice.status == S.STAMPED.value))).scalar() + 1
    snap_tot = (related.snapshot or {}).get("totales", {})
    doc = {
        "uuid": related.uuid, "series": related.series, "folio": str(related.folio) if related.folio else None,
        "installment": installment, "previous_balance": f"{previous:.2f}", "amount_paid": f"{amount:.2f}",
        "invoice_total": f"{related.total:.2f}",
        "transfers": [{"tax": t["tax"], "factor": t["factor"], "rate": t["rate"], "base": t["base"], "amount": t["amount"]}
                      for t in snap_tot.get("traslados", [])],
        "withholdings": [{"tax": t["tax"], "rate": _infer_rate(t, related), "base": t["base"], "amount": t["amount"]}
                         for t in snap_tot.get("retenciones", [])],
    }
    tz = ZoneInfo(settings.TIMEZONE)
    pd_local = payment_date.astimezone(tz) if payment_date.tzinfo else payment_date
    inv = Invoice(
        cfdi_type="P", status=S.DRAFT.value, origin="panel", customer_id=related.customer_id,
        receiver_rfc=related.receiver_rfc, receiver_name=related.receiver_name, receiver_zip=related.receiver_zip,
        receiver_regime=related.receiver_regime, cfdi_use="CP01", receiver_email=related.receiver_email,
        currency="XXX", public_token=new_public_token(), created_by=getattr(user, "id", None),
        payment_data={"payment_date": pd_local.strftime("%Y-%m-%dT%H:%M:%S"), "payment_form": payment_form,
                      "amount": f"{amount:.2f}", "operation_number": operation_number, "documents": [doc]},
    )
    db.add(inv)
    await db.flush()
    db.add(PaymentAllocation(payment_invoice_id=inv.id, related_invoice_id=related.id, installment=installment,
                             previous_balance=previous, amount_paid=amount, remaining_balance=previous - amount))
    await audit.record(db, "PAYMENT_DRAFT", user=user, ip=ip, entity_type="invoice", entity_id=inv.id,
                       payload={"related_uuid": related.uuid, "amount": amount, "installment": installment})
    await db.commit()
    await db.refresh(inv)
    return inv


def _infer_rate(t: dict, related: Invoice) -> str:
    base, amount = D(t["base"]), D(t["amount"])
    if base == 0:
        return "0.000000"
    for i in related.items:
        for r in (i.isr_withholding_rate if t["tax"] == "001" else i.iva_withholding_rate,):
            if r is not None and q2(base * r) == q2(amount):
                return f"{r:.6f}"
    return f"{(amount / base).quantize(Decimal('0.000001'))}"
