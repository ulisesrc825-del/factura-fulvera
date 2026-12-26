"""Clientes (receptores) y productos/servicios."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..fiscal.rfc import normalize_rfc, validate_rfc
from ..models import Customer, Product, User
from ..services import audit
from ..services.serializers import customer_out, product_out
from .deps import ADMIN, EMITTERS, READERS, client_ip, require
from .schemas import CustomerIn, ProductIn

router = APIRouter(tags=["catálogos"])


@router.get("/customers")
async def list_customers(q: str | None = None, include_inactive: bool = False, _: User = Depends(require(*READERS)),
                         db: AsyncSession = Depends(get_db)):
    stmt = select(Customer).order_by(Customer.legal_name).limit(500)
    if not include_inactive:
        stmt = stmt.where(Customer.is_active.is_(True))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Customer.rfc.ilike(like), Customer.legal_name.ilike(like), Customer.email.ilike(like)))
    return [customer_out(c) for c in (await db.execute(stmt)).scalars()]


def _apply_customer(c: Customer, body: CustomerIn) -> None:
    rfc = normalize_rfc(body.rfc)
    if err := validate_rfc(rfc):
        raise HTTPException(422, err)
    c.rfc = rfc
    c.legal_name = " ".join(body.legal_name.upper().split())
    c.zip_code, c.tax_regime, c.cfdi_use = body.zip_code, body.tax_regime, body.cfdi_use
    c.email, c.phone, c.notes = body.email, body.phone, body.notes


@router.post("/customers", status_code=201)
async def create_customer(body: CustomerIn, request: Request, user: User = Depends(require(*EMITTERS)),
                          db: AsyncSession = Depends(get_db)):
    c = Customer()
    _apply_customer(c, body)
    db.add(c)
    await db.flush()
    await audit.record(db, "CUSTOMER_CREATED", user=user, ip=client_ip(request), entity_type="customer", entity_id=c.id,
                       payload={"rfc": c.rfc})
    await db.commit()
    return customer_out(c)


@router.get("/customers/{cid}")
async def get_customer(cid: int, _: User = Depends(require(*READERS)), db: AsyncSession = Depends(get_db)):
    c = await db.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Cliente no encontrado")
    return customer_out(c)


@router.put("/customers/{cid}")
async def update_customer(cid: int, body: CustomerIn, request: Request, user: User = Depends(require(*EMITTERS)),
                          db: AsyncSession = Depends(get_db)):
    c = await db.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Cliente no encontrado")
    _apply_customer(c, body)
    await audit.record(db, "CUSTOMER_UPDATED", user=user, ip=client_ip(request), entity_type="customer", entity_id=c.id)
    await db.commit()
    return customer_out(c)


@router.delete("/customers/{cid}")
async def deactivate_customer(cid: int, request: Request, user: User = Depends(require(*EMITTERS)),
                              db: AsyncSession = Depends(get_db)):
    c = await db.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Cliente no encontrado")
    c.is_active = False
    await audit.record(db, "CUSTOMER_DEACTIVATED", user=user, ip=client_ip(request), entity_type="customer", entity_id=c.id)
    await db.commit()
    return {"ok": True}


@router.get("/products")
async def list_products(q: str | None = None, include_inactive: bool = False, _: User = Depends(require(*READERS)),
                        db: AsyncSession = Depends(get_db)):
    stmt = select(Product).order_by(Product.description).limit(1000)
    if not include_inactive:
        stmt = stmt.where(Product.is_active.is_(True))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Product.sku.ilike(like), Product.description.ilike(like), Product.sat_product_code.ilike(like)))
    return [product_out(p) for p in (await db.execute(stmt)).scalars()]


def _apply_product(p: Product, body: ProductIn) -> None:
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    p.sat_unit_code = body.sat_unit_code.upper()
    if body.tax_object != "02":
        p.iva_rate = p.ieps_rate = p.isr_withholding_rate = p.iva_withholding_rate = None


@router.post("/products", status_code=201)
async def create_product(body: ProductIn, request: Request, user: User = Depends(require(*ADMIN)),
                         db: AsyncSession = Depends(get_db)):
    p = Product()
    _apply_product(p, body)
    db.add(p)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Ya existe un producto con ese SKU")
    await audit.record(db, "PRODUCT_CREATED", user=user, ip=client_ip(request), entity_type="product", entity_id=p.id,
                       payload={"sku": p.sku, "price": p.unit_price})
    await db.commit()
    return product_out(p)


@router.put("/products/{pid}")
async def update_product(pid: int, body: ProductIn, request: Request, user: User = Depends(require(*ADMIN)),
                         db: AsyncSession = Depends(get_db)):
    p = await db.get(Product, pid)
    if not p:
        raise HTTPException(404, "Producto no encontrado")
    _apply_product(p, body)
    try:
        await audit.record(db, "PRODUCT_UPDATED", user=user, ip=client_ip(request), entity_type="product",
                           entity_id=p.id, payload={"sku": p.sku, "price": p.unit_price})
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Ya existe un producto con ese SKU")
    return product_out(p)


@router.delete("/products/{pid}")
async def deactivate_product(pid: int, request: Request, user: User = Depends(require(*ADMIN)),
                             db: AsyncSession = Depends(get_db)):
    p = await db.get(Product, pid)
    if not p:
        raise HTTPException(404, "Producto no encontrado")
    p.is_active = False
    await audit.record(db, "PRODUCT_DEACTIVATED", user=user, ip=client_ip(request), entity_type="product", entity_id=p.id)
    await db.commit()
    return {"ok": True}
