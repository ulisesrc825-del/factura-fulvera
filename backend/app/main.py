"""Aplicación FastAPI — Fulvera Facturación CFDI 4.0 (single-tenant)."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import DBAPIError

from .api import routes_admin, routes_auth, routes_catalog, routes_invoices, routes_ops, routes_public
from .config import BASE_DIR, settings
from .fiscal.state_machine import TransitionError
from .services.invoices import BusinessError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    docs_url=None if settings.ENV == "production" else f"{settings.API_PREFIX}/docs",
    openapi_url=None if settings.ENV == "production" else f"{settings.API_PREFIX}/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if settings.ENV == "production":
        resp.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
    if request.url.path.startswith(settings.API_PREFIX):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


@app.exception_handler(BusinessError)
async def business_error(_: Request, exc: BusinessError):
    return JSONResponse({"detail": {"message": exc.message, **exc.extra}}, status_code=exc.status)


@app.exception_handler(TransitionError)
async def transition_error(_: Request, exc: TransitionError):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(DBAPIError)
async def db_error(_: Request, exc: DBAPIError):
    msg = str(exc.orig) if exc.orig else str(exc)
    if "inmutable" in msg or "append-only" in msg or "timbrado" in msg:
        return JSONResponse({"detail": "Operación bloqueada: el registro es inmutable."}, status_code=409)
    logging.getLogger("fulvera").exception("Error de base de datos")
    return JSONResponse({"detail": "Error de base de datos"}, status_code=500)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    errors = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse({"detail": {"message": "Datos inválidos", "errors": errors}}, status_code=422)


for r in (routes_auth.router, routes_admin.router, routes_catalog.router, routes_invoices.router,
          routes_public.staff, routes_public.public, routes_ops.router):
    app.include_router(r, prefix=settings.API_PREFIX)


@app.get(f"{settings.API_PREFIX}/health")
async def health():
    return {"ok": True, "env": settings.ENV, "queue": settings.QUEUE_MODE, "storage": settings.STORAGE_BACKEND,
            "pac": settings.PAC_PROVIDER}


# Sirve el frontend compilado si existe (despliegue en un solo proceso). En Docker lo sirve Nginx.
DIST = (BASE_DIR.parent / "frontend" / "dist").resolve()
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        target = (DIST / full_path).resolve()
        if full_path and DIST in target.parents and target.is_file():
            return FileResponse(target)
        return FileResponse(DIST / "index.html")
