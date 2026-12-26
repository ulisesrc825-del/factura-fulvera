"""Despacho de tareas: Celery+Redis en producción, asyncio en proceso para desarrollo."""
from __future__ import annotations

import asyncio
import logging

from ..config import settings

log = logging.getLogger("fulvera.queue")
_tasks: set[asyncio.Task] = set()


def _spawn(coro_factory, delay: float):
    async def runner():
        if delay:
            await asyncio.sleep(delay)
        try:
            await coro_factory()
        except Exception:  # pragma: no cover - log de errores en background
            log.exception("Fallo en tarea en segundo plano")

    t = asyncio.get_running_loop().create_task(runner())
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


def dispatch_stamp(invoice_id: int, delay: float = 0) -> None:
    if settings.QUEUE_MODE == "celery":
        from ..worker import stamp_invoice_task

        stamp_invoice_task.apply_async(args=[invoice_id], countdown=delay or None)
    else:
        from .invoices import process_stamp

        _spawn(lambda: process_stamp(invoice_id), delay)


def dispatch_cancel(invoice_id: int, delay: float = 0) -> None:
    if settings.QUEUE_MODE == "celery":
        from ..worker import cancel_invoice_task

        cancel_invoice_task.apply_async(args=[invoice_id], countdown=delay or None)
    else:
        from .invoices import process_cancel

        _spawn(lambda: process_cancel(invoice_id), delay)


def dispatch_cancel_check(invoice_id: int, delay: float = 0, attempt: int = 1) -> None:
    if settings.QUEUE_MODE == "celery":
        from ..worker import check_cancel_task

        check_cancel_task.apply_async(args=[invoice_id, attempt], countdown=delay or None)
    else:
        from .invoices import check_cancel

        _spawn(lambda: check_cancel(invoice_id, attempt), delay)


def dispatch_email(invoice_id: int, to: str | None = None) -> None:
    if settings.QUEUE_MODE == "celery":
        from ..worker import email_invoice_task

        email_invoice_task.apply_async(args=[invoice_id, to])
    else:
        from .notify import send_invoice_email

        _spawn(lambda: send_invoice_email(invoice_id, to), 0)


async def drain() -> None:
    """Espera a que terminen las tareas inline (útil en pruebas)."""
    while _tasks:
        await asyncio.gather(*list(_tasks), return_exceptions=True)
