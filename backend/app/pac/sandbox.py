"""PAC de pruebas local. Valida el sello real con el certificado del XML y simula al SAT.

Simulaciones útiles para demostrar el flujo completo:
- Nombre del receptor que contenga "RECHAZO" → rechazo CFDI40145 (receptor no en LCO).
- Re-envío del mismo XML sellado → devuelve el mismo UUID (comportamiento 307 de los PAC).
- Cancelación: queda "pending" y se acepta tras SANDBOX_CANCEL_DELAY_SECONDS.
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
import uuid as uuidlib
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from lxml import etree

from ..config import settings
from ..fiscal.cfdi_xml import add_tfd, verify_seal
from .base import CancelResult, StampResult

RFC_PAC = "SPR190613I52"
NO_CERT_SAT = "30001000000500003456"
_STATE = Path(settings.LOCAL_STORAGE_DIR) / "_sandbox_pac.json"


def _load() -> dict:
    if _STATE.exists():
        return json.loads(_STATE.read_text())
    return {"stamped": {}, "cancels": {}}


def _save(st: dict) -> None:
    _STATE.parent.mkdir(parents=True, exist_ok=True)
    _STATE.write_text(json.dumps(st))


class SandboxPAC:
    name = "sandbox"

    async def stamp(self, xml: bytes, idempotency_key: str) -> StampResult:
        try:
            root = etree.fromstring(xml)
        except etree.XMLSyntaxError as e:
            return StampResult(ok=False, error_code="301", error_message=f"XML mal formado: {e}")
        if not verify_seal(xml):
            return StampResult(ok=False, error_code="CFDI40102",
                               error_message="El resultado de la digestión debe ser igual al resultado de la desencripción del sello.")
        receptor = root.find("{http://www.sat.gob.mx/cfd/4}Receptor")
        if receptor is not None and "RECHAZO" in (receptor.get("Nombre") or "").upper():
            return StampResult(ok=False, error_code="CFDI40145",
                               error_message="El campo Nombre del receptor debe pertenecer al nombre asociado al RFC registrado en el campo Rfc del Receptor.")
        sello = root.get("Sello")
        digest = hashlib.sha256(sello.encode()).hexdigest()
        st = _load()
        if digest in st["stamped"]:
            prev = st["stamped"][digest]
            return StampResult(ok=True, uuid=prev["uuid"], xml=base64.b64decode(prev["xml"]), stamped_at=prev["fecha"])
        new_uuid = str(uuidlib.uuid4()).upper()
        fecha = datetime.now(ZoneInfo(settings.TIMEZONE)).strftime("%Y-%m-%dT%H:%M:%S")
        sello_sat = base64.b64encode(hashlib.sha512((new_uuid + sello).encode()).digest() * 4).decode()
        stamped = add_tfd(xml, {
            "Version": "1.1", "UUID": new_uuid, "FechaTimbrado": fecha, "RfcProvCertif": RFC_PAC,
            "SelloCFD": sello, "NoCertificadoSAT": NO_CERT_SAT, "SelloSAT": sello_sat,
        })
        st["stamped"][digest] = {"uuid": new_uuid, "xml": base64.b64encode(stamped).decode(), "fecha": fecha}
        _save(st)
        return StampResult(ok=True, uuid=new_uuid, xml=stamped, stamped_at=fecha)

    async def cancel(self, *, uuid, rfc_emisor, rfc_receptor, total, reason, substitute_uuid, cer, key, password):
        if reason == "01" and not substitute_uuid:
            return CancelResult("rejected", "Motivo 01 requiere el folio fiscal que sustituye.")
        st = _load()
        st["cancels"][uuid] = {"requested": time.time(), "reason": reason}
        _save(st)
        return CancelResult("pending", "Solicitud recibida por el SAT (sandbox). En proceso de cancelación.")

    async def cancel_status(self, *, uuid, rfc_emisor, rfc_receptor, total):
        st = _load()
        c = st["cancels"].get(uuid)
        if not c:
            return CancelResult("error", "No existe solicitud de cancelación para este UUID.")
        if time.time() - c["requested"] < settings.SANDBOX_CANCEL_DELAY_SECONDS:
            return CancelResult("pending", "En proceso")
        fecha = datetime.now(ZoneInfo(settings.TIMEZONE)).strftime("%Y-%m-%dT%H:%M:%S")
        ack = (
            f'<?xml version="1.0" encoding="UTF-8"?>\n<Acuse Fecha="{fecha}" RfcEmisor="{rfc_emisor}" '
            f'xmlns="http://cancelacfd.sat.gob.mx"><Folios><UUID>{uuid}</UUID><EstatusUUID>201</EstatusUUID>'
            f'<Motivo>{c["reason"]}</Motivo></Folios><Signature>SANDBOX</Signature></Acuse>'
        ).encode()
        return CancelResult("accepted", "Cancelado sin aceptación (sandbox)", ack_xml=ack)
