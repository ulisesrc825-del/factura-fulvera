"""Adaptador REST para SW Sapien (PAC autorizado). Timbra XML ya sellado ("stamp").

IMPORTANTE: verifica rutas y formatos contra la documentación vigente del PAC y prueba primero
en su ambiente de pruebas (PAC_URL=https://services.test.sw.com.mx) antes de producción.
Para usar otro PAC, implementa la misma interfaz de `PACClient` (pac/base.py).
"""
from __future__ import annotations

import base64
import time

import httpx

from ..config import settings
from .base import CancelResult, StampResult

TIMEOUT = httpx.Timeout(45.0, connect=10.0)


class SWSapienPAC:
    name = "sw"

    def __init__(self):
        self._token = settings.PAC_TOKEN
        self._token_ts = 0.0

    async def _auth(self, client: httpx.AsyncClient) -> str:
        if self._token and (settings.PAC_TOKEN or time.time() - self._token_ts < 3600):
            return self._token
        r = await client.post(f"{settings.PAC_URL}/security/authenticate",
                              headers={"user": settings.PAC_USER or "", "password": settings.PAC_PASSWORD or ""})
        r.raise_for_status()
        self._token = r.json()["data"]["token"]
        self._token_ts = time.time()
        return self._token

    async def stamp(self, xml: bytes, idempotency_key: str) -> StampResult:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, http2=False) as client:
                token = await self._auth(client)
                r = await client.post(
                    f"{settings.PAC_URL}/cfdi33/stamp/v4",
                    headers={"Authorization": f"bearer {token}", "Idempotency-Key": idempotency_key},
                    files={"xml": ("cfdi.xml", xml, "application/xml")},
                )
        except httpx.HTTPError as e:
            return StampResult(ok=False, transient=True, error_code="PAC_RED", error_message=str(e))
        body = _json(r)
        if r.status_code >= 500:
            return StampResult(ok=False, transient=True, error_code=str(r.status_code),
                               error_message=body.get("message") or r.text[:500])
        if body.get("status") == "success":
            data = body["data"]
            return StampResult(ok=True, uuid=data["uuid"].upper(), xml=data["cfdi"].encode("utf-8"),
                               stamped_at=data.get("fechaTimbrado"))
        msg = body.get("message") or "Rechazo del PAC"
        code = msg.split(".")[0].split(" ")[0] if msg else "PAC"
        return StampResult(ok=False, error_code=code, error_message=f"{msg} {body.get('messageDetail') or ''}".strip())

    async def cancel(self, *, uuid, rfc_emisor, rfc_receptor, total, reason, substitute_uuid, cer, key, password):
        payload = {
            "uuid": uuid, "password": bytes(password).decode(), "rfc": rfc_emisor, "motivo": reason,
            "foliosustitucion": substitute_uuid or "", "b64Cer": base64.b64encode(bytes(cer)).decode(),
            "b64Key": base64.b64encode(bytes(key)).decode(),
        }
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                token = await self._auth(client)
                r = await client.post(f"{settings.PAC_URL}/cfdi33/cancel/csd", json=payload,
                                      headers={"Authorization": f"bearer {token}"})
        except httpx.HTTPError as e:
            return CancelResult("error", str(e))
        finally:
            payload.clear()
        body = _json(r)
        if body.get("status") != "success":
            return CancelResult("rejected", body.get("message") or r.text[:500])
        data = body.get("data", {})
        ack = data.get("acuse")
        statuses = data.get("uuid", {})
        code = str(statuses.get(uuid) or statuses.get(uuid.lower()) or "")
        if code in ("201", "202"):
            return CancelResult("pending", "Solicitud aceptada por el SAT; en espera de cancelación definitiva.",
                                ack_xml=ack.encode() if ack else None)
        return CancelResult("rejected", f"Estatus SAT {code}")

    async def cancel_status(self, *, uuid, rfc_emisor, rfc_receptor, total):
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                r = await client.get(
                    "https://consultaqr.facturaelectronica.sat.gob.mx/ConsultaCFDIService.svc",
                    params={"re": rfc_emisor, "rr": rfc_receptor, "tt": total, "id": uuid},
                )
        except httpx.HTTPError as e:
            return CancelResult("error", str(e))
        text = r.text
        if "<a:Estado>Cancelado</a:Estado>" in text:
            return CancelResult("accepted", "Cancelado ante el SAT")
        if "Solicitud rechazada" in text:
            return CancelResult("rejected", "El receptor rechazó la cancelación")
        return CancelResult("pending", "En proceso de cancelación")


def _json(r: httpx.Response) -> dict:
    try:
        return r.json()
    except ValueError:
        return {}
