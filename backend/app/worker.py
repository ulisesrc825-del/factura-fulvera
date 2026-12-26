"""Worker Celery (Redis como broker). Ejecutar:

    celery -A app.worker worker -l info            (Linux/Docker)
    celery -A app.worker worker -l info -P solo    (Windows)
"""
from __future__ import annotations

import asyncio

from celery import Celery
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.pool import NullPool

from . import db as dbmod
from .config import settings

celery_app = Celery("fulvera", broker=settings.REDIS_URL, backend=None)
celery_app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_default_queue="cfdi",
    broker_connection_retry_on_startup=True,
    timezone=settings.TIMEZONE,
)


def _run(coro_factory):
    """Cada tarea corre en su propio event loop con un engine sin pool (seguro entre loops)."""

    async def main():
        from sqlalchemy.ext.asyncio import create_async_engine

        kwargs = {"poolclass": NullPool}
        engine = create_async_engine(settings.DATABASE_URL, **kwargs)
        dbmod.SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
        try:
            await coro_factory()
        finally:
            await engine.dispose()

    asyncio.run(main())


@celery_app.task(name="cfdi.stamp", bind=True, max_retries=3)
def stamp_invoice_task(self, invoice_id: int):
    from .services.invoices import process_stamp

    _run(lambda: process_stamp(invoice_id))


@celery_app.task(name="cfdi.cancel")
def cancel_invoice_task(invoice_id: int):
    from .services.invoices import process_cancel

    _run(lambda: process_cancel(invoice_id))


@celery_app.task(name="cfdi.cancel_check")
def check_cancel_task(invoice_id: int, attempt: int = 1):
    from .services.invoices import check_cancel

    _run(lambda: check_cancel(invoice_id, attempt))


@celery_app.task(name="cfdi.email")
def email_invoice_task(invoice_id: int, to: str | None = None):
    from .services.notify import send_invoice_email

    _run(lambda: send_invoice_email(invoice_id, to))


app = celery_app
