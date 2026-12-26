from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class StampResult:
    ok: bool
    uuid: str | None = None
    xml: bytes | None = None
    stamped_at: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    transient: bool = False  # error de red/servicio: reintentar con la misma Idempotency-Key


@dataclass
class CancelResult:
    status: str  # accepted | pending | rejected | error
    message: str | None = None
    ack_xml: bytes | None = None
    extra: dict = field(default_factory=dict)


class PACClient(Protocol):
    name: str

    async def stamp(self, xml: bytes, idempotency_key: str) -> StampResult: ...

    async def cancel(self, *, uuid: str, rfc_emisor: str, rfc_receptor: str, total: str, reason: str,
                     substitute_uuid: str | None, cer: bytes, key: bytes, password: bytes) -> CancelResult: ...

    async def cancel_status(self, *, uuid: str, rfc_emisor: str, rfc_receptor: str, total: str) -> CancelResult: ...


class PACError(Exception):
    pass
