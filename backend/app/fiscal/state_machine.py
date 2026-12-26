"""Máquina de estados finita del comprobante (validada por software y triggers en BD)."""
from __future__ import annotations

from ..models import InvoiceStatus as S

TRANSITIONS: dict[str, set[str]] = {
    S.DRAFT: {S.VALIDATED},
    S.VALIDATED: {S.DRAFT, S.STAMPING_PENDING},
    S.STAMPING_PENDING: {S.STAMPED, S.REJECTED},
    S.REJECTED: {S.DRAFT, S.VALIDATED},
    S.STAMPED: {S.CANCEL_PENDING},
    # El receptor puede rechazar la cancelación: el CFDI vuelve a quedar vigente.
    S.CANCEL_PENDING: {S.CANCELLED, S.STAMPED},
    S.CANCELLED: set(),
}
TRANSITIONS = {k.value: {v.value for v in vs} for k, vs in TRANSITIONS.items()}

EDITABLE = {S.DRAFT.value, S.VALIDATED.value, S.REJECTED.value}
LOCKED = {S.STAMPED.value, S.CANCEL_PENDING.value, S.CANCELLED.value}

LABELS = {
    "DRAFT": "Borrador",
    "VALIDATED": "Validada",
    "STAMPING_PENDING": "Timbrando",
    "STAMPED": "Timbrada",
    "REJECTED": "Rechazada",
    "CANCEL_PENDING": "Cancelación pendiente",
    "CANCELLED": "Cancelada",
}


class TransitionError(Exception):
    pass


def can_transition(current: str, target: str) -> bool:
    return target in TRANSITIONS.get(current, set())


def transition(invoice, target: str) -> None:
    if not can_transition(invoice.status, target):
        raise TransitionError(
            f"Transición no permitida: {LABELS.get(invoice.status, invoice.status)} → {LABELS.get(target, target)}"
        )
    invoice.status = target
