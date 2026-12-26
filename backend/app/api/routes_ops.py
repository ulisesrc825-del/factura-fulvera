"""Reportes SAT, auditoría, descarga firmada local y webhook del PAC."""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_db
from ..fiscal.state_machine import transition
from ..models import AuditLog, Invoice, InvoiceStatus as S, User
from ..services import audit, reports
from ..services.invoices import finalize_cancel, get_company
from ..services.serializers import invoice_out
from ..services.storage import get_storage, verify_local
from .deps import ADMIN, FINANCE, READERS, client_ip, require

router = APIRouter(tags=["operación"])


@router.get("/reports/overview")
async def overview(_: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db)):
    tz = ZoneInfo(settings.TIMEZONE)
    now = datetime.now(tz)
    months = []
    y, m = now.year, now.month
    for _i in range(6):
        months.append((y, m))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    series = []
    current = None
    for (yy, mm) in reversed(months):
        rep = await reports.monthly(db, yy, mm)
        if (yy, mm) == (now.year, now.month):
            current = rep
        series.append({"period": rep["period"], "ingresos": rep["ingresos"]["total"], "egresos": rep["egresos"]["total"],
                       "iva": rep["iva"]["neto_facturado"], "count": rep["ingresos"]["count"]})
    counts = dict((await db.execute(select(Invoice.status, func.count()).group_by(Invoice.status))).all())
    recent = (await db.execute(select(Invoice).order_by(Invoice.created_at.desc()).limit(8))).scalars().all()
    ppd = (await db.execute(select(Invoice).where(Invoice.payment_method == "PPD", Invoice.cfdi_type == "I",
                                                  Invoice.status == S.STAMPED.value))).scalars().all()
    receivable = sum((i.total - (i.amount_paid or Decimal(0)) for i in ppd), Decimal(0))
    company = await get_company(db)
    csd_days = None
    if company and company.csd_valid_to:
        csd_days = (company.csd_valid_to - datetime.now(timezone.utc)).days
    return {
        "period": current["period"] if current else None,
        "month": {k: current[k] for k in ("ingresos", "egresos", "iva", "pagos", "cancelaciones")} if current else None,
        "series": series, "status_counts": counts, "recent": [invoice_out(i) for i in recent],
        "receivable_ppd": f"{receivable:.2f}", "csd_days_left": csd_days,
    }


@router.get("/reports/monthly")
async def monthly(year: int = Query(..., ge=2022, le=2100), month: int = Query(..., ge=1, le=12),
                  _: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db)):
    return await reports.monthly(db, year, month)


@router.get("/reports/monthly/package")
async def monthly_package(request: Request, year: int = Query(..., ge=2022, le=2100), month: int = Query(..., ge=1, le=12),
                          user: User = Depends(require(*FINANCE)), db: AsyncSession = Depends(get_db)):
    data, meta = await reports.monthly_package(db, year, month)
    await audit.record(db, "DOWNLOAD_MONTHLY_PACKAGE", user=user, ip=client_ip(request), entity_type="period",
                       entity_id=meta["period"], payload={**meta, "zip_sha256": hashlib.sha256(data).hexdigest()})
    await db.commit()
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="CFDI_{meta["period"]}.zip"'})


@router.get("/audit")
async def audit_list(action: str | None = None, entity_type: str | None = None, page: int = Query(1, ge=1),
                     page_size: int = Query(50, ge=1, le=200), _: User = Depends(require(*ADMIN)),
                     db: AsyncSession = Depends(get_db)):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar()
    rows = (await db.execute(stmt.order_by(AuditLog.id.desc()).offset((page - 1) * page_size).limit(page_size))).scalars()
    return {"total": total, "items": [
        {"id": r.id, "ts": r.ts, "user_email": r.user_email, "ip": r.ip, "action": r.action, "entity_type": r.entity_type,
         "entity_id": r.entity_id, "payload": r.payload, "payload_hash": r.payload_hash, "entry_hash": r.entry_hash}
        for r in rows]}


@router.get("/audit/verify")
async def audit_verify(_: User = Depends(require(*ADMIN)), db: AsyncSession = Depends(get_db)):
    return await audit.verify_chain(db)


@router.get("/files")
async def local_file(key: str, exp: int, name: str, sig: str):
    if settings.STORAGE_BACKEND != "local":
        raise HTTPException(404)
    if not verify_local(key, exp, name, sig):
        raise HTTPException(403, "Enlace expirado o inválido")
    try:
        data = await get_storage().get(key)
    except (FileNotFoundError, ValueError):
        raise HTTPException(404, "Archivo no encontrado")
    media = "application/pdf" if key.endswith(".pdf") else "application/xml"
    safe = "".join(ch for ch in name if ch.isalnum() or ch in "-_.")
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{safe}"',
                                                     "Cache-Control": "private, no-store"})


@router.post("/webhooks/pac")
async def pac_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """Notificaciones del PAC (p. ej. resolución de cancelación). Firma HMAC-SHA256 obligatoria."""
    body = await request.body()
    sig = request.headers.get("X-PAC-Signature", "")
    expected = hmac.new(settings.PAC_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig.removeprefix("sha256="), expected):
        raise HTTPException(401, "Firma inválida")
    ts = request.headers.get("X-PAC-Timestamp")
    if ts and abs(datetime.now(timezone.utc).timestamp() - int(ts)) > 300:
        raise HTTPException(401, "Notificación expirada")
    payload = json.loads(body or b"{}")
    uuid = (payload.get("uuid") or "").upper()
    inv = (await db.execute(select(Invoice).where(Invoice.uuid == uuid))).scalar_one_or_none()
    if not inv:
        raise HTTPException(404, "UUID desconocido")
    event = payload.get("event")
    await audit.record(db, "PAC_WEBHOOK", ip=client_ip(request), entity_type="invoice", entity_id=inv.id,
                       payload={"event": event, "uuid": uuid})
    if inv.status == S.CANCEL_PENDING.value:
        if event == "cancellation.accepted":
            ack = payload.get("acuse")
            await finalize_cancel(db, inv, ack.encode() if ack else None, "Cancelación confirmada por el PAC")
            return {"ok": True}
        if event == "cancellation.rejected":
            transition(inv, S.STAMPED.value)
            inv.cancel_message = f"Cancelación rechazada: {payload.get('message', '')}"
    await db.commit()
    return {"ok": True}
