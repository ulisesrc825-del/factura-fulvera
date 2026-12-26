"""Prueba de extremo a extremo del flujo completo con PAC sandbox, cola inline y SQLite."""
import io
import uuid
import zipfile
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pyotp
import pytest
from sqlalchemy import text

from app.cli import _seed_demo
from app.db import engine
from app.db_triggers import install_triggers
from app.fiscal.cfdi_xml import verify_seal
from app.main import app
from app.models import Base
from app.services.queue import drain


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


def key():
    return {"Idempotency-Key": str(uuid.uuid4())}


def invoice_payload(**over):
    p = {
        "cfdi_type": "I", "receiver_rfc": "XIA190128J61", "receiver_name": "XENON INDUSTRIAL ARTICLES",
        "receiver_zip": "76343", "receiver_regime": "601", "cfdi_use": "G03", "payment_form": "03",
        "payment_method": "PUE",
        "items": [
            {"sat_product_code": "80101500", "sat_unit_code": "HUR", "description": "Consultoría", "quantity": "2",
             "unit_price": "950", "iva_rate": "0.160000"},
            {"sat_product_code": "50202300", "sat_unit_code": "H87", "description": "Bebida", "quantity": "3",
             "unit_price": "22", "iva_rate": "0.160000", "ieps_rate": "0.080000"},
        ],
    }
    p.update(over)
    return p


async def download(c, url):
    r = await c.get(url)
    assert r.status_code == 200, r.text
    return r.content


@pytest.mark.asyncio
async def test_full_flow():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(install_triggers)
    await _seed_demo()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        # --- Auth ---
        r = await c.post("/api/auth/token", json={"email": "operativo@fulvera.mx", "password": "Operativo2025!"})
        op = r.json()["access_token"]
        r = await c.post("/api/auth/token", json={"email": "admin@fulvera.mx", "password": "Fulvera2025!"})
        assert r.json()["mfa_required"]
        r = await c.post("/api/auth/mfa/verify", json={"mfa_token": r.json()["mfa_token"],
                                                       "code": pyotp.TOTP("JBSWY3DPEHPK3PXPFULVERA2DEMO2345").now()})
        adm = r.json()["access_token"]
        r = await c.post("/api/auth/token", json={"email": "contador@fulvera.mx", "password": "Contador2025!"})
        cont = r.json()["access_token"]
        assert (await c.post("/api/auth/token", json={"email": "admin@fulvera.mx", "password": "mal"})).status_code == 401
        assert (await c.get("/api/invoices")).status_code == 401
        assert (await c.post("/api/products", headers=H(op), json={})).status_code in (403, 422)

        # --- Emisión directa ---
        r = await c.post("/api/invoices", headers=H(op), json=invoice_payload(save_customer=True))
        assert r.status_code == 201, r.text
        inv = r.json()
        assert inv["total"] == "2286.68"  # 1900 + 66 + 5.28 IEPS + 304 + 11.40 IVA
        r = await c.post(f"/api/invoices/{inv['id']}/validate", headers=H(op))
        pf = r.json()["preflight"]
        assert pf["status"] == "amber", pf  # CP sin catálogo
        assert r.json()["invoice"]["status"] == "VALIDATED"
        r = await c.post(f"/api/invoices/{inv['id']}/stamp", headers={**H(op), **key()}, json={})
        assert r.status_code == 428
        k = key()
        r = await c.post(f"/api/invoices/{inv['id']}/stamp", headers={**H(op), **k}, json={"confirm_warnings": True})
        assert r.status_code == 202, r.text
        await drain()
        r = await c.post(f"/api/invoices/{inv['id']}/stamp", headers={**H(op), **k}, json={"confirm_warnings": True})
        assert r.json()["replayed"] is True
        inv = (await c.get(f"/api/invoices/{inv['id']}", headers=H(op))).json()
        assert inv["status"] == "STAMPED", inv
        assert inv["uuid"] and inv["snapshot"]["totales"]["total"] == "2286.68"
        links = (await c.get(f"/api/invoices/{inv['id']}/files", headers=H(cont))).json()
        xml = await download(c, links["xml_url"])
        assert b"TimbreFiscalDigital" in xml and verify_seal(xml)
        pdf = await download(c, links["pdf_url"])
        assert pdf.startswith(b"%PDF")
        # enlace manipulado
        bad = links["xml_url"].replace("sig=", "sig=0")
        assert (await c.get(bad)).status_code == 403

        # --- Inmutabilidad ---
        r = await c.put(f"/api/invoices/{inv['id']}", headers=H(op), json=invoice_payload())
        assert r.status_code == 409
        with pytest.raises(Exception):
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE invoices SET total='1' WHERE id=:i"), {"i": inv["id"]})
        with pytest.raises(Exception):
            async with engine.begin() as conn:
                await conn.execute(text("DELETE FROM audit_log"))

        # --- Preflight rojo ---
        r = await c.post("/api/invoices", headers=H(op), json=invoice_payload(receiver_rfc="ABC991332XX1", cfdi_use="D01"))
        bad_inv = r.json()
        r = await c.post(f"/api/invoices/{bad_inv['id']}/validate", headers=H(op))
        codes = {i["code"] for i in r.json()["preflight"]["issues"]}
        assert r.json()["preflight"]["status"] == "red" and "RFC_INVALIDO" in codes
        assert r.json()["invoice"]["status"] == "DRAFT"
        assert (await c.delete(f"/api/invoices/{bad_inv['id']}", headers=H(op))).status_code == 200

        # --- Rechazo del PAC ---
        r = await c.post("/api/invoices", headers=H(op), json=invoice_payload(receiver_name="RECHAZO PRUEBA"))
        rej = r.json()
        await c.post(f"/api/invoices/{rej['id']}/validate", headers=H(op))
        await c.post(f"/api/invoices/{rej['id']}/stamp", headers={**H(op), **key()}, json={"confirm_warnings": True})
        await drain()
        rej = (await c.get(f"/api/invoices/{rej['id']}", headers=H(op))).json()
        assert rej["status"] == "REJECTED" and rej["pac_error_code"] == "CFDI40145"
        assert rej["editable"]

        # --- PPD + complemento de pago ---
        r = await c.post("/api/invoices", headers=H(op), json=invoice_payload(payment_method="PPD", payment_form="99"))
        ppd = r.json()
        await c.post(f"/api/invoices/{ppd['id']}/validate", headers=H(op))
        await c.post(f"/api/invoices/{ppd['id']}/stamp", headers={**H(op), **key()}, json={"confirm_warnings": True})
        await drain()
        r = await c.post(f"/api/invoices/{ppd['id']}/payments", headers=H(op), json={
            "payment_date": datetime.now(timezone.utc).isoformat(), "payment_form": "03", "amount": "1000.00"})
        assert r.status_code == 201, r.text
        pago = r.json()
        r = await c.post(f"/api/invoices/{pago['id']}/validate", headers=H(op))
        assert r.json()["preflight"]["status"] in ("green", "amber"), r.json()
        await c.post(f"/api/invoices/{pago['id']}/stamp", headers={**H(op), **key()}, json={"confirm_warnings": True})
        await drain()
        pago = (await c.get(f"/api/invoices/{pago['id']}", headers=H(op))).json()
        assert pago["status"] == "STAMPED", pago
        links = (await c.get(f"/api/invoices/{pago['id']}/files", headers=H(op))).json()
        pxml = await download(c, links["xml_url"])
        assert b"pago20:Pagos" in pxml and verify_seal(pxml)
        ppd = (await c.get(f"/api/invoices/{ppd['id']}", headers=H(op))).json()
        assert ppd["balance"] == "1286.68"
        r = await c.post(f"/api/invoices/{ppd['id']}/cancel", headers=H(adm), json={"reason": "02"})
        assert r.status_code == 409  # tiene complemento vigente
        assert (await c.post(f"/api/invoices/{inv['id']}/cancel", headers=H(op), json={"reason": "02"})).status_code == 403

        # --- Nota de crédito ---
        r = await c.post(f"/api/invoices/{inv['id']}/credit-note", headers=H(op))
        nc = r.json()
        assert nc["cfdi_type"] == "E" and nc["related_uuids"] == [inv["uuid"]]
        await c.post(f"/api/invoices/{nc['id']}/validate", headers=H(op))
        await c.post(f"/api/invoices/{nc['id']}/stamp", headers={**H(op), **key()}, json={"confirm_warnings": True})
        await drain()
        assert (await c.get(f"/api/invoices/{nc['id']}", headers=H(op))).json()["status"] == "STAMPED"

        # --- Cancelación ---
        r = await c.post(f"/api/invoices/{rej['id']}/validate", headers=H(op))  # sigue rechazado por nombre
        r = await c.post(f"/api/invoices/{inv['id']}/cancel", headers=H(adm), json={"reason": "02"})
        assert r.status_code == 202 and r.json()["status"] == "CANCEL_PENDING"
        await drain()
        inv = (await c.get(f"/api/invoices/{inv['id']}", headers=H(adm))).json()
        assert inv["status"] == "CANCELLED" and inv["has_cancel_ack"], inv

        # --- Autoservicio ---
        prods = (await c.get("/api/products", headers=H(op))).json()
        caf = next(p for p in prods if p["sku"] == "CAF-001")
        r = await c.post("/api/selfservice/tickets", headers=H(op), json={
            "reference": "T-0001", "payment_form": "04", "items": [{"product_id": caf["id"], "quantity": "2"}]})
        ticket = r.json()
        r = await c.post("/api/public/tickets/lookup", json={"code": ticket["code"], "total": ticket["total"]})
        tok = r.json()["token"]
        receiver = {"rfc": "MASO451221PM4", "legal_name": "Maria Olivia Martinez Sagaz", "zip_code": "80290",
                    "tax_regime": "612", "cfdi_use": "G03", "email": "olivia@example.com"}
        r = await c.post(f"/api/public/tickets/{tok}/preflight", json={**receiver, "cfdi_use": "D01", "tax_regime": "601"})
        assert r.json()["status"] == "red"
        r = await c.post(f"/api/public/tickets/{tok}/invoice", json=receiver, headers=key())
        assert r.status_code == 202, r.text
        await drain()
        pub = (await c.get(f"/api/public/invoices/{r.json()['public_token']}")).json()
        assert pub["status"] == "STAMPED", pub
        t = (await c.get(f"/api/public/tickets/{tok}")).json()
        assert t["status"] == "INVOICED"
        r = await c.post(f"/api/public/tickets/{tok}/invoice", json=receiver, headers=key())
        assert r.json()["status"] == "STAMPED"  # no duplica

        # --- Reportes ---
        now = datetime.now()
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("America/Mexico_City"))
        rep = (await c.get(f"/api/reports/monthly?year={now.year}&month={now.month}", headers=H(cont))).json()
        assert rep["ingresos"]["count"] == 2  # PPD + autoservicio (la primera fue cancelada)
        assert rep["egresos"]["count"] == 1 and rep["pagos"]["count"] == 1
        assert rep["cancelaciones"]["count"] == 1
        r = await c.get(f"/api/reports/monthly/package?year={now.year}&month={now.month}", headers=H(op))
        assert r.status_code == 403
        r = await c.get(f"/api/reports/monthly/package?year={now.year}&month={now.month}", headers=H(cont))
        z = zipfile.ZipFile(io.BytesIO(r.content))
        names = z.namelist()
        assert any(n.startswith("cancelados/ingresos/") for n in names)
        assert any(n.startswith("cancelados/acuses/") for n in names)
        assert any(n.startswith("vigentes/pagos/") for n in names)
        assert any(n.endswith(".csv") for n in names)
        ov = (await c.get("/api/reports/overview", headers=H(op))).json()
        assert len(ov["series"]) == 6

        # --- Auditoría ---
        v = (await c.get("/api/audit/verify", headers=H(adm))).json()
        assert v["ok"] and v["checked"] > 10
        assert (await c.get("/api/audit", headers=H(op))).status_code == 403
        actions = {i["action"] for i in (await c.get("/api/audit?page_size=200", headers=H(adm))).json()["items"]}
        assert {"STAMP", "CANCEL", "DOWNLOAD_MONTHLY_PACKAGE", "LOGIN"} <= actions
