"""Preflight fiscal CFDI 4.0 → semáforo.

- red (Coral #F43F5E): errores bloqueantes.
- amber (Ámbar #F59E0B): advertencias no bloqueantes (requieren confirmación al timbrar).
- green (Esmeralda #10B981): listo para VALIDATED.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from ..config import settings
from . import catalogs as cat
from .calculator import D, ZERO, compute_totals
from .rfc import GENERIC, GENERIC_FOREIGN, GENERIC_NATIONAL, has_capital_regime_suffix, normalize_rfc, person_type, validate_rfc

UUID_RE = re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")
CP_RE = re.compile(r"^\d{5}$")
PROD_RE = re.compile(r"^\d{8}$")


@dataclass
class Issue:
    level: str  # red | amber
    code: str
    message: str
    field: str | None = None

    def as_dict(self):
        return {"level": self.level, "code": self.code, "message": self.message, "field": self.field}


@dataclass
class PreflightContext:
    company: object | None
    postal_catalog_loaded: bool = False
    receiver_zip_exists: bool | None = None
    related_ok: dict[str, str] = field(default_factory=dict)  # uuid -> status


def run_preflight(data: dict, ctx: PreflightContext) -> dict:
    issues: list[Issue] = []

    def red(code, msg, f=None):
        issues.append(Issue("red", code, msg, f))

    def amber(code, msg, f=None):
        issues.append(Issue("amber", code, msg, f))

    ctype = data.get("cfdi_type", "I")
    company = ctx.company

    # ---------- Emisor ----------
    if company is None:
        red("EMISOR_SIN_PERFIL", "No existe el perfil fiscal del emisor. Completa la configuración inicial.")
    else:
        if not company.csd_cer_enc:
            red("CSD_FALTANTE", "No hay un Certificado de Sello Digital (CSD) cargado.")
        elif company.csd_valid_to:
            now = datetime.now(timezone.utc)
            if company.csd_valid_to < now:
                red("CSD_VENCIDO", "El CSD está vencido. Renuévalo ante el SAT y cárgalo en Configuración.")
            elif company.csd_valid_to < now + timedelta(days=30):
                amber("CSD_POR_VENCER", f"El CSD vence el {company.csd_valid_to:%d/%m/%Y}.")
        ptype_e = person_type(company.rfc)
        reg = cat.REGIMENES.get(company.tax_regime)
        if reg and ptype_e and not (reg[1] if ptype_e == "fisica" else reg[2]):
            red("EMISOR_REGIMEN", "El régimen fiscal del emisor no corresponde a su tipo de persona.")

    # ---------- Receptor ----------
    rfc = normalize_rfc(data.get("receiver_rfc", ""))
    name = (data.get("receiver_name") or "").strip()
    zip_code = (data.get("receiver_zip") or "").strip()
    regime = data.get("receiver_regime") or ""
    use = data.get("cfdi_use") or ""

    err = validate_rfc(rfc)
    if not rfc:
        red("RFC_VACIO", "Captura el RFC del receptor.", "receiver_rfc")
    elif err:
        red("RFC_INVALIDO", err, "receiver_rfc")
    if not name:
        red("NOMBRE_VACIO", "Captura el nombre o razón social del receptor.", "receiver_name")
    elif has_capital_regime_suffix(name):
        amber("NOMBRE_REGIMEN_CAPITAL",
              "CFDI 4.0: el nombre debe ir sin régimen societario (p. ej. sin 'S.A. DE C.V.'), tal como en la Constancia de Situación Fiscal.",
              "receiver_name")

    if not CP_RE.match(zip_code) or zip_code.startswith("00"):
        red("CP_INVALIDO", "El código postal debe tener 5 dígitos válidos.", "receiver_zip")
    elif ctx.postal_catalog_loaded and ctx.receiver_zip_exists is False:
        red("CP_NO_CATALOGO", f"El código postal {zip_code} no existe en el catálogo c_CodigoPostal del SAT.", "receiver_zip")
    elif not ctx.postal_catalog_loaded:
        amber("CP_SIN_CATALOGO", "Catálogo de códigos postales SAT no cargado: el CP solo se validó por formato.", "receiver_zip")

    if rfc == GENERIC_FOREIGN:
        red("RECEPTOR_EXTRANJERO", "Receptores extranjeros (XEXX010101000) no están habilitados en esta versión.", "receiver_rfc")
    if rfc == GENERIC_NATIONAL:
        if regime != "616":
            red("GENERICO_REGIMEN", "Para el RFC genérico XAXX010101000 el régimen debe ser 616 (Sin obligaciones fiscales).", "receiver_regime")
        if use not in ("S01", "CP01"):
            red("GENERICO_USO", "Para el RFC genérico XAXX010101000 el Uso CFDI debe ser S01 (Sin efectos fiscales).", "cfdi_use")
        if company and zip_code and zip_code != company.zip_code:
            red("GENERICO_CP", "Para el RFC genérico, el código postal del receptor debe ser igual al lugar de expedición.", "receiver_zip")
        if name.upper() == "PUBLICO EN GENERAL" and ctype == "I" and not data.get("global_info"):
            red("GLOBAL_INFO", "Factura global a PÚBLICO EN GENERAL: falta Información Global (periodicidad, mes y año).")

    ptype = person_type(rfc) if rfc not in GENERIC else "fisica"
    r = cat.REGIMENES.get(regime)
    if not r:
        red("REGIMEN_INVALIDO", "Selecciona un régimen fiscal válido del catálogo SAT.", "receiver_regime")
    elif ptype and rfc not in GENERIC and not (r[1] if ptype == "fisica" else r[2]):
        red("REGIMEN_TIPO_PERSONA",
            f"El régimen {regime} no aplica a persona {'física' if ptype == 'fisica' else 'moral'} (RFC de {len(rfc)} caracteres).",
            "receiver_regime")

    u = cat.USOS_CFDI.get(use)
    if not u:
        red("USO_INVALIDO", "Selecciona un Uso CFDI válido.", "cfdi_use")
    else:
        if r and regime not in u[3]:
            red("USO_REGIMEN", f"El Uso CFDI {use} ({u[0]}) no es compatible con el régimen {regime} ({r[0]}).", "cfdi_use")
        if ptype and rfc not in GENERIC and not (u[1] if ptype == "fisica" else u[2]):
            red("USO_TIPO_PERSONA", f"El Uso CFDI {use} no aplica a personas {'físicas' if ptype == 'fisica' else 'morales'}.", "cfdi_use")
        if ctype == "P" and use != "CP01":
            red("USO_PAGO", "Los CFDI de Pago deben usar el Uso CFDI CP01.", "cfdi_use")
        if ctype == "E" and use not in ("G02", "S01"):
            amber("USO_EGRESO", "Para notas de crédito se recomienda el Uso CFDI G02 (Devoluciones, descuentos o bonificaciones).", "cfdi_use")

    # ---------- Relaciones ----------
    related = data.get("related_uuids") or []
    if ctype == "E" and (not related or not data.get("related_type")):
        red("EGRESO_SIN_RELACION", "Una nota de crédito debe relacionar el UUID de la factura origen (tipo de relación 01).")
    for uid in related:
        if not UUID_RE.match(uid or ""):
            red("UUID_RELACIONADO", f"UUID relacionado inválido: {uid}", "related_uuids")
        elif ctx.related_ok and ctx.related_ok.get(uid.upper()) not in (None, "STAMPED", "CANCEL_PENDING", "CANCELLED"):
            amber("UUID_RELACIONADO_ESTADO", f"El CFDI relacionado {uid} no está timbrado en este sistema.")
    if related and data.get("related_type") and data["related_type"] not in cat.TIPOS_RELACION:
        red("TIPO_RELACION", "Tipo de relación inválido.", "related_type")

    # ---------- Pago ----------
    totals = None
    if ctype in ("I", "E"):
        method, form = data.get("payment_method"), data.get("payment_form")
        if method not in cat.METODOS_PAGO:
            red("METODO_PAGO", "Selecciona el método de pago (PUE o PPD).", "payment_method")
        if form not in cat.FORMAS_PAGO:
            red("FORMA_PAGO", "Selecciona una forma de pago válida.", "payment_form")
        if method == "PPD" and form != "99":
            red("PPD_FORMA", "Con método PPD la forma de pago debe ser 99 (Por definir).", "payment_form")
        if method == "PUE" and form == "99":
            red("PUE_FORMA", "Con método PUE la forma de pago no puede ser 99 (Por definir).", "payment_form")
        if ctype == "E" and method == "PPD":
            red("EGRESO_PPD", "Las notas de crédito deben emitirse con método PUE.", "payment_method")
        currency = data.get("currency") or "MXN"
        if currency not in cat.MONEDAS:
            red("MONEDA", "Moneda no soportada.", "currency")
        elif currency != "MXN" and D(data.get("exchange_rate")) <= ZERO:
            red("TIPO_CAMBIO", "Indica el tipo de cambio para moneda extranjera.", "exchange_rate")

        # ---------- Conceptos ----------
        items = data.get("items") or []
        if not items:
            red("SIN_CONCEPTOS", "Agrega al menos un concepto.", "items")
        for idx, it in enumerate(items, start=1):
            f = f"items.{idx - 1}"
            desc = (it.get("description") or "").strip()
            if not desc:
                red("CONCEPTO_DESCRIPCION", f"Concepto {idx}: falta la descripción.", f)
            code = it.get("sat_product_code") or ""
            if not PROD_RE.match(code):
                red("CLAVE_PROD_SERV", f"Concepto {idx}: la ClaveProdServ debe tener 8 dígitos.", f)
            elif code == "01010101":
                amber("CLAVE_GENERICA", f"Concepto {idx}: '01010101 No existe en el catálogo' solo debe usarse si no hay una clave aplicable.", f)
            elif code not in cat.CLAVES_PROD_SERV:
                amber("CLAVE_NO_SUGERIDA", f"Concepto {idx}: la clave {code} no está en la lista de claves sugeridas; confirma que exista en c_ClaveProdServ.", f)
            unit = it.get("sat_unit_code") or ""
            if not unit:
                red("CLAVE_UNIDAD", f"Concepto {idx}: falta la ClaveUnidad.", f)
            elif unit not in cat.CLAVES_UNIDAD:
                amber("CLAVE_UNIDAD_NO_SUGERIDA", f"Concepto {idx}: la unidad {unit} no está en la lista sugerida.", f)
            try:
                qty, price, disc = D(it.get("quantity")), D(it.get("unit_price")), D(it.get("discount"))
            except (ValueError, TypeError):
                red("CONCEPTO_MONTOS", f"Concepto {idx}: cantidades o importes no numéricos.", f)
                continue
            if qty <= ZERO:
                red("CANTIDAD", f"Concepto {idx}: la cantidad debe ser mayor a cero.", f)
            if price < ZERO:
                red("VALOR_UNITARIO", f"Concepto {idx}: el valor unitario no puede ser negativo.", f)
            if disc < ZERO or disc > qty * price:
                red("DESCUENTO", f"Concepto {idx}: el descuento no puede ser negativo ni mayor al importe.", f)
            obj = it.get("tax_object", "02")
            if obj not in cat.OBJETOS_IMPUESTO:
                red("OBJETO_IMP", f"Concepto {idx}: Objeto de impuesto inválido.", f)
            has_tax = bool(it.get("iva_rate") or it.get("ieps_rate") or it.get("isr_withholding_rate") or it.get("iva_withholding_rate"))
            if obj == "02" and not has_tax:
                red("OBJETO_SIN_IMPUESTO", f"Concepto {idx}: con ObjetoImp 02 debes indicar al menos un impuesto (IVA 16%, 8%, 0% o exento).", f)
            if obj in ("01", "03", "04") and has_tax:
                red("OBJETO_CON_IMPUESTO", f"Concepto {idx}: con ObjetoImp {obj} no deben desglosarse impuestos.", f)
            iva = it.get("iva_rate")
            if iva and iva not in cat.TASAS_IVA:
                red("TASA_IVA", f"Concepto {idx}: tasa de IVA no válida.", f)
            if it.get("iva_withholding_rate") and ptype == "fisica" and rfc not in GENERIC:
                amber("RET_IVA_FISICA", f"Concepto {idx}: normalmente solo las personas morales retienen IVA.", f)

        if not any(i.level == "red" and i.code in ("CONCEPTO_MONTOS",) for i in issues) and items:
            try:
                totals = compute_totals(items)
            except (ValueError, TypeError) as e:
                red("CALCULO", f"No fue posible calcular los importes: {e}")
        if totals:
            if totals.total <= ZERO:
                red("TOTAL_CERO", "El total del comprobante debe ser mayor a cero.")
            if totals.total >= settings.HIGH_AMOUNT_THRESHOLD:
                amber("MONTO_ELEVADO",
                      f"Monto elevado (${totals.total:,.2f}). Confirma manualmente antes de timbrar.")
            if form == "01" and totals.total > settings.CASH_DEDUCTIBLE_LIMIT and use not in ("S01",):
                amber("EFECTIVO_DEDUCIBLE",
                      f"Pagos en efectivo mayores a ${settings.CASH_DEDUCTIBLE_LIMIT:,.0f} no son deducibles para el receptor.")

    elif ctype == "P":
        pd = data.get("payment_data") or {}
        if not pd.get("payment_form") or pd.get("payment_form") == "99":
            red("PAGO_FORMA", "Indica la forma en que se recibió el pago (no puede ser 99).")
        if D(pd.get("amount")) <= ZERO:
            red("PAGO_MONTO", "El monto del pago debe ser mayor a cero.")
        if not pd.get("documents"):
            red("PAGO_DOCUMENTOS", "Relaciona al menos una factura PPD.")
        for doc in pd.get("documents", []):
            if D(doc.get("amount_paid")) > D(doc.get("previous_balance")):
                red("PAGO_EXCEDE", f"El pago a {doc.get('uuid')} excede el saldo insoluto.")

    level = "red" if any(i.level == "red" for i in issues) else "amber" if issues else "green"
    return {
        "status": level,
        "issues": [i.as_dict() for i in issues],
        "totals": totals.as_dict() if totals else None,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
