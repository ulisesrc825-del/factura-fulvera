"""Entrega por correo del CFDI (XML + PDF adjuntos) y enlace al portal del cliente."""
from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage

from .. import db as dbmod
from ..config import settings
from ..models import Invoice
from . import audit
from .storage import get_storage

log = logging.getLogger("fulvera.notify")


def portal_url(inv: Invoice) -> str:
    return f"{settings.PUBLIC_BASE_URL}/c/{inv.public_token}"


def _send(msg: EmailMessage) -> None:
    if settings.SMTP_SSL:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, context=ssl.create_default_context(), timeout=20) as s:
            if settings.SMTP_USER:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD or "")
            s.send_message(msg)
        return
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as s:
        if settings.SMTP_STARTTLS:
            s.starttls(context=ssl.create_default_context())
        if settings.SMTP_USER:
            s.login(settings.SMTP_USER, settings.SMTP_PASSWORD or "")
        s.send_message(msg)


async def send_invoice_email(invoice_id: int, to: str | None = None) -> bool:
    async with dbmod.SessionLocal() as db:
        inv = await db.get(Invoice, invoice_id)
        if not inv or not inv.uuid:
            return False
        to = to or inv.receiver_email
        if not to:
            return False
        storage = get_storage()
        snap = inv.snapshot or {}
        emisor = snap.get("emisor", {})
        name = emisor.get("trade_name") or emisor.get("nombre") or settings.APP_NAME
        folio = f"{inv.series or ''}{inv.folio or ''}"
        msg = EmailMessage()
        msg["Subject"] = f"{name} · CFDI {folio} · {inv.uuid}"
        msg["From"] = settings.SMTP_FROM
        msg["To"] = to
        total = snap.get("totales", {}).get("total", "0.00")
        msg.set_content(
            f"Hola {inv.receiver_name},\n\nTe compartimos tu comprobante fiscal digital {folio}.\n"
            f"Folio fiscal: {inv.uuid}\nTotal: ${total}\n\nTambién puedes consultarlo y descargarlo en:\n{portal_url(inv)}\n\n"
            f"Gracias por tu preferencia.\n{name}"
        )
        msg.add_alternative(f"""
<div style="font-family:Inter,Segoe UI,Arial,sans-serif;background:#F8FAFC;padding:24px">
  <div style="max-width:560px;margin:auto;background:#fff;border-radius:16px;overflow:hidden;border:1px solid #E2E8F0">
    <div style="background:#6D28D9;color:#fff;padding:20px 24px;font-size:18px;font-weight:700">{name}</div>
    <div style="padding:24px;color:#0F172A">
      <p>Hola <b>{inv.receiver_name}</b>,</p>
      <p>Tu comprobante fiscal <b>{folio}</b> está listo.</p>
      <table style="width:100%;font-size:14px;margin:16px 0">
        <tr><td style="color:#64748B">Folio fiscal</td><td style="text-align:right;font-family:monospace">{inv.uuid}</td></tr>
        <tr><td style="color:#64748B">Total</td><td style="text-align:right;font-weight:700">${total}</td></tr>
      </table>
      <a href="{portal_url(inv)}" style="display:inline-block;background:#0891B2;color:#fff;text-decoration:none;padding:12px 20px;border-radius:10px;font-weight:600">Ver y descargar</a>
      <p style="color:#64748B;font-size:12px;margin-top:24px">Adjuntamos el XML y el PDF. Este correo se generó automáticamente.</p>
    </div>
  </div>
</div>""", subtype="html")
        if inv.xml_key:
            msg.add_attachment(await storage.get(inv.xml_key), maintype="application", subtype="xml", filename=f"{inv.uuid}.xml")
        if inv.pdf_key:
            msg.add_attachment(await storage.get(inv.pdf_key), maintype="application", subtype="pdf", filename=f"{inv.uuid}.pdf")
        try:
            await asyncio.to_thread(_send, msg)
        except Exception as e:
            log.warning("No se pudo enviar correo de %s: %s", inv.uuid, e)
            await audit.record(db, "EMAIL_FAILED", entity_type="invoice", entity_id=inv.id, payload={"to": to, "error": str(e)})
            await db.commit()
            return False
        await audit.record(db, "EMAIL_SENT", entity_type="invoice", entity_id=inv.id, payload={"to": to})
        await db.commit()
        return True
