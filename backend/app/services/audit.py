"""Audit log inmutable con hash SHA-256 del payload y encadenamiento (tamper-evident)."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AuditLog

GENESIS = "0" * 64


def _default(o):
    if isinstance(o, Decimal):
        return str(o)
    if isinstance(o, datetime):
        return o.isoformat()
    if isinstance(o, bytes):
        return hashlib.sha256(o).hexdigest()
    return str(o)


def canonical(payload) -> str:
    return json.dumps(payload or {}, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=_default)


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _entry_hash(prev, ts, user_id, ip, action, etype, eid, phash) -> str:
    return sha256("|".join(str(x or "") for x in (prev, ts, user_id, ip, action, etype, eid, phash)))


async def record(db: AsyncSession, action: str, *, user=None, ip: str | None = None, entity_type: str | None = None,
                 entity_id=None, payload: dict | None = None) -> AuditLog:
    """Agrega un evento. Debe llamarse dentro de la transacción del cambio auditado."""
    if db.bind.dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(7700101)"))  # serializa la cadena
    prev = (await db.execute(select(AuditLog.entry_hash).order_by(AuditLog.id.desc()).limit(1))).scalar()
    prev = prev or GENESIS
    ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    data = json.loads(canonical(payload))
    phash = sha256(canonical(data))
    uid = getattr(user, "id", None)
    entry = AuditLog(
        ts=ts, user_id=uid, user_email=getattr(user, "email", None), ip=ip, action=action,
        entity_type=entity_type, entity_id=None if entity_id is None else str(entity_id), payload=data,
        payload_hash=phash, prev_hash=prev,
        entry_hash=_entry_hash(prev, ts, uid, ip, action, entity_type, entity_id, phash),
    )
    db.add(entry)
    await db.flush()
    return entry


async def verify_chain(db: AsyncSession) -> dict:
    rows = (await db.execute(select(AuditLog).order_by(AuditLog.id))).scalars().all()
    prev = GENESIS
    for r in rows:
        phash = sha256(canonical(r.payload))
        expected = _entry_hash(prev, r.ts, r.user_id, r.ip, r.action, r.entity_type, r.entity_id, phash)
        if r.prev_hash != prev or r.payload_hash != phash or r.entry_hash != expected:
            return {"ok": False, "checked": len(rows), "broken_at": r.id}
        prev = r.entry_hash
    return {"ok": True, "checked": len(rows), "broken_at": None}
