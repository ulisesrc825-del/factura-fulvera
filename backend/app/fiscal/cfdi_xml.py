"""Construcción del XML CFDI 4.0, cadena original (orden del XSLT oficial) y sello SHA256withRSA."""
from __future__ import annotations

import base64
import re
from datetime import datetime
from decimal import Decimal

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

from .calculator import D, compute_totals, fmt_money, fmt_qty, q2, q6

NS_CFDI = "http://www.sat.gob.mx/cfd/4"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"
NS_PAGO = "http://www.sat.gob.mx/Pagos20"
NS_TFD = "http://www.sat.gob.mx/TimbreFiscalDigital"
SCHEMA_CFDI = "http://www.sat.gob.mx/cfd/4 http://www.sat.gob.mx/sitio_internet/cfd/4/cfdv40.xsd"
SCHEMA_PAGO = "http://www.sat.gob.mx/Pagos20 http://www.sat.gob.mx/sitio_internet/cfd/Pagos/Pagos20.xsd"
SCHEMA_TFD = ("http://www.sat.gob.mx/TimbreFiscalDigital "
              "http://www.sat.gob.mx/sitio_internet/cfd/TimbreFiscalDigital/TimbreFiscalDigitalv11.xsd")


def C(tag):
    return f"{{{NS_CFDI}}}{tag}"


def P(tag):
    return f"{{{NS_PAGO}}}{tag}"


# Orden de atributos según cadenaoriginal_4_0.xslt / Pagos20.xslt
ATTR_ORDER: dict[str, list[str]] = {
    "Comprobante": ["Version", "Serie", "Folio", "Fecha", "FormaPago", "NoCertificado", "CondicionesDePago",
                    "SubTotal", "Descuento", "Moneda", "TipoCambio", "Total", "TipoDeComprobante",
                    "Exportacion", "MetodoPago", "LugarExpedicion", "Confirmacion"],
    "InformacionGlobal": ["Periodicidad", "Meses", "Año"],
    "CfdiRelacionados": ["TipoRelacion"],
    "CfdiRelacionado": ["UUID"],
    "Emisor": ["Rfc", "Nombre", "RegimenFiscal", "FacAtrAdquirente"],
    "Receptor": ["Rfc", "Nombre", "DomicilioFiscalReceptor", "ResidenciaFiscal", "NumRegIdTrib",
                 "RegimenFiscalReceptor", "UsoCFDI"],
    "Concepto": ["ClaveProdServ", "NoIdentificacion", "Cantidad", "ClaveUnidad", "Unidad", "Descripcion",
                 "ValorUnitario", "Importe", "Descuento", "ObjetoImp"],
    "Traslado": ["Base", "Impuesto", "TipoFactor", "TasaOCuota", "Importe"],
    "Retencion": ["Base", "Impuesto", "TipoFactor", "TasaOCuota", "Importe"],
    # Pagos 2.0
    "Pagos": ["Version"],
    "Totales": ["TotalRetencionesIVA", "TotalRetencionesISR", "TotalRetencionesIEPS",
                "TotalTrasladosBaseIVA16", "TotalTrasladosImpuestoIVA16", "TotalTrasladosBaseIVA8",
                "TotalTrasladosImpuestoIVA8", "TotalTrasladosBaseIVA0", "TotalTrasladosImpuestoIVA0",
                "TotalTrasladosBaseIVAExento", "MontoTotalPagos"],
    "Pago": ["FechaPago", "FormaDePagoP", "MonedaP", "TipoCambioP", "Monto", "NumOperacion", "RfcEmisorCtaOrd",
             "NomBancoOrdExt", "CtaOrdenante", "RfcEmisorCtaBen", "CtaBeneficiario", "TipoCadPago", "CertPago",
             "CadPago", "SelloPago"],
    "DoctoRelacionado": ["IdDocumento", "Serie", "Folio", "MonedaDR", "EquivalenciaDR", "NumParcialidad",
                         "ImpSaldoAnt", "ImpPagado", "ImpSaldoInsoluto", "ObjetoImpDR"],
    "RetencionDR": ["BaseDR", "ImpuestoDR", "TipoFactorDR", "TasaOCuotaDR", "ImporteDR"],
    "TrasladoDR": ["BaseDR", "ImpuestoDR", "TipoFactorDR", "TasaOCuotaDR", "ImporteDR"],
    "RetencionP": ["ImpuestoP", "ImporteP"],
    "TrasladoP": ["BaseP", "ImpuestoP", "TipoFactorP", "TasaOCuotaP", "ImporteP"],
}
# Elementos contenedor sin atributos propios en la cadena
_PASSTHROUGH = {"Conceptos", "Impuestos", "Traslados", "Retenciones", "Complemento", "ImpuestosDR",
                "RetencionesDR", "TrasladosDR", "ImpuestosP", "RetencionesP", "TrasladosP"}
_WS = re.compile(r"\s+")


# ------------------------------------------------------------------ Certificados
def load_certificate(cer_der: bytes) -> x509.Certificate:
    return x509.load_der_x509_certificate(bytes(cer_der))


def certificate_number(cert: x509.Certificate) -> str:
    """NoCertificado SAT: el serial (hex) codifica 20 dígitos ASCII."""
    hexs = format(cert.serial_number, "x")
    if len(hexs) % 2:
        hexs = "0" + hexs
    raw = bytes.fromhex(hexs)
    try:
        s = raw.decode("ascii")
        if s.isdigit():
            return s
    except UnicodeDecodeError:
        pass
    return str(cert.serial_number)[:20]


def certificate_rfc(cert: x509.Certificate) -> str | None:
    """El SAT incluye el RFC en el atributo x500UniqueIdentifier (2.5.4.45) del sujeto."""
    for attr in cert.subject:
        if attr.oid.dotted_string == "2.5.4.45":
            return str(attr.value).split("/")[0].strip()
    return None


def load_private_key(key_der: bytes, password: bytes):
    return serialization.load_der_private_key(bytes(key_der), password=bytes(password))


# ------------------------------------------------------------------ Cadena original
def _norm(v: str) -> str:
    return _WS.sub(" ", v).strip()


def cadena_original(root: etree._Element) -> str:
    parts: list[str] = []

    def local(el):
        return etree.QName(el).localname

    def walk(el):
        name = local(el)
        if name == "TimbreFiscalDigital":
            return
        if name == "Impuestos" and el.getparent() is not None and local(el.getparent()) == "Comprobante":
            # Comprobante/Impuestos: retenciones, TotalImpuestosRetenidos, traslados, TotalImpuestosTrasladados
            for child in el:
                if local(child) == "Retenciones":
                    walk(child)
            if el.get("TotalImpuestosRetenidos") is not None:
                parts.append(_norm(el.get("TotalImpuestosRetenidos")))
            for child in el:
                if local(child) == "Traslados":
                    walk(child)
            if el.get("TotalImpuestosTrasladados") is not None:
                parts.append(_norm(el.get("TotalImpuestosTrasladados")))
            return
        if name not in _PASSTHROUGH:
            for attr in ATTR_ORDER.get(name, []):
                v = el.get(attr)
                if v is not None:
                    parts.append(_norm(v))
        for child in el:
            if isinstance(child.tag, str):
                walk(child)

    walk(root)
    return "||" + "|".join(parts) + "||"


def sign(cadena: str, private_key) -> str:
    sig = private_key.sign(cadena.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(sig).decode()


def verify_seal(xml_bytes: bytes) -> bool:
    root = etree.fromstring(xml_bytes)
    cert = x509.load_der_x509_certificate(base64.b64decode(root.get("Certificado")))
    cadena = cadena_original(root)
    try:
        cert.public_key().verify(base64.b64decode(root.get("Sello")), cadena.encode("utf-8"),
                                 padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ Construcción
def _set(el, attrs: dict):
    for k, v in attrs.items():
        if v is not None and v != "":
            el.set(k, str(v))


def _tax_el(parent, tag, line, concept_level: bool):
    el = etree.SubElement(parent, C(tag))
    attrs = {}
    if concept_level or tag == "Traslado":
        attrs["Base"] = fmt_money(line.base)
    attrs["Impuesto"] = line.tax
    if concept_level or tag == "Traslado":
        attrs["TipoFactor"] = line.factor
        if line.rate is not None:
            attrs["TasaOCuota"] = f"{line.rate:.6f}"
    if line.amount is not None:
        attrs["Importe"] = fmt_money(line.amount)
    _set(el, attrs)
    return el


def build_cfdi(invoice, company, cert_b64: str, cert_number: str, fecha: datetime) -> etree._Element:
    """Construye el árbol XML (sin Sello) a partir del modelo Invoice."""
    is_pago = invoice.cfdi_type == "P"
    nsmap = {"cfdi": NS_CFDI, "xsi": NS_XSI}
    if is_pago:
        nsmap["pago20"] = NS_PAGO
    root = etree.Element(C("Comprobante"), nsmap=nsmap)
    root.set(f"{{{NS_XSI}}}schemaLocation", SCHEMA_CFDI + (" " + SCHEMA_PAGO if is_pago else ""))

    items = [_item_dict(i) for i in invoice.items]
    totals = compute_totals(items) if not is_pago else None

    attrs = {
        "Version": "4.0",
        "Serie": invoice.series,
        "Folio": invoice.folio,
        "Fecha": fecha.strftime("%Y-%m-%dT%H:%M:%S"),
        "FormaPago": None if is_pago else invoice.payment_form,
        "NoCertificado": cert_number,
        "Certificado": cert_b64,
        "CondicionesDePago": None if is_pago else invoice.payment_conditions,
        "SubTotal": "0" if is_pago else fmt_money(totals.subtotal),
        "Descuento": fmt_money(totals.discount) if totals and totals.discount > 0 else None,
        "Moneda": "XXX" if is_pago else invoice.currency,
        "TipoCambio": (fmt_qty(invoice.exchange_rate) if invoice.currency not in ("MXN", "XXX") and not is_pago else None),
        "Total": "0" if is_pago else fmt_money(totals.total),
        "TipoDeComprobante": invoice.cfdi_type,
        "Exportacion": invoice.export_code or "01",
        "MetodoPago": None if is_pago else invoice.payment_method,
        "LugarExpedicion": company.zip_code,
    }
    _set(root, attrs)

    if invoice.global_info:
        gi = etree.SubElement(root, C("InformacionGlobal"))
        _set(gi, {"Periodicidad": invoice.global_info.get("periodicity"),
                  "Meses": invoice.global_info.get("months"), "Año": invoice.global_info.get("year")})

    if invoice.related_uuids and invoice.related_type:
        rel = etree.SubElement(root, C("CfdiRelacionados"), TipoRelacion=invoice.related_type)
        for u in invoice.related_uuids:
            etree.SubElement(rel, C("CfdiRelacionado"), UUID=u.upper())

    _set(etree.SubElement(root, C("Emisor")),
         {"Rfc": company.rfc, "Nombre": company.legal_name.upper(), "RegimenFiscal": company.tax_regime})
    _set(etree.SubElement(root, C("Receptor")), {
        "Rfc": invoice.receiver_rfc, "Nombre": invoice.receiver_name.upper(),
        "DomicilioFiscalReceptor": invoice.receiver_zip, "RegimenFiscalReceptor": invoice.receiver_regime,
        "UsoCFDI": invoice.cfdi_use,
    })

    conceptos = etree.SubElement(root, C("Conceptos"))
    if is_pago:
        _set(etree.SubElement(conceptos, C("Concepto")), {
            "ClaveProdServ": "84111506", "Cantidad": "1", "ClaveUnidad": "ACT", "Descripcion": "Pago",
            "ValorUnitario": "0", "Importe": "0", "ObjetoImp": "01"})
    else:
        for it, res in zip(invoice.items, totals.items):
            c = etree.SubElement(conceptos, C("Concepto"))
            _set(c, {
                "ClaveProdServ": it.sat_product_code, "NoIdentificacion": it.sku, "Cantidad": fmt_qty(it.quantity),
                "ClaveUnidad": it.sat_unit_code, "Unidad": it.unit_name, "Descripcion": _norm(it.description),
                "ValorUnitario": fmt_qty(it.unit_price), "Importe": fmt_money(res.amount),
                "Descuento": fmt_money(res.discount) if res.discount > 0 else None, "ObjetoImp": it.tax_object,
            })
            if it.tax_object == "02" and (res.transfers or res.withholdings):
                imp = etree.SubElement(c, C("Impuestos"))
                if res.transfers:
                    tr = etree.SubElement(imp, C("Traslados"))
                    for t in res.transfers:
                        _tax_el(tr, "Traslado", t, True)
                if res.withholdings:
                    rt = etree.SubElement(imp, C("Retenciones"))
                    for t in res.withholdings:
                        _tax_el(rt, "Retencion", t, True)

        if totals.transfers or totals.withholdings:
            imp = etree.SubElement(root, C("Impuestos"))
            if totals.withholdings:
                imp.set("TotalImpuestosRetenidos", fmt_money(totals.total_withheld))
                rt = etree.SubElement(imp, C("Retenciones"))
                for t in totals.withholdings:
                    _tax_el(rt, "Retencion", t, False)
            if totals.transfers:
                if totals.has_taxable_transfer:
                    imp.set("TotalImpuestosTrasladados", fmt_money(totals.total_transferred))
                tr = etree.SubElement(imp, C("Traslados"))
                for t in totals.transfers:
                    _tax_el(tr, "Traslado", t, False)

    if is_pago:
        comp = etree.SubElement(root, C("Complemento"))
        comp.append(build_pagos(invoice.payment_data))
    return root


def _item_dict(i) -> dict:
    return {
        "quantity": i.quantity, "unit_price": i.unit_price, "discount": i.discount, "tax_object": i.tax_object,
        "iva_rate": i.iva_rate, "ieps_rate": i.ieps_rate, "isr_withholding_rate": i.isr_withholding_rate,
        "iva_withholding_rate": i.iva_withholding_rate,
    }


def payment_tax_breakdown(doc: dict) -> tuple[list[dict], list[dict]]:
    """Prorratea los impuestos de la factura PPD según el monto pagado (6 decimales)."""
    factor = D(doc["amount_paid"]) / D(doc["invoice_total"])
    transfers, withholdings = [], []
    for t in doc.get("transfers", []):
        base = q6(D(t["base"]) * factor)
        amount = None if t["rate"] is None else q6(base * D(t["rate"]))
        transfers.append({"base": base, "tax": t["tax"], "factor": t["factor"], "rate": t["rate"], "amount": amount})
    for t in doc.get("withholdings", []):
        base = q6(D(t["base"]) * factor)
        withholdings.append({"base": base, "tax": t["tax"], "factor": "Tasa", "rate": t["rate"],
                             "amount": q6(D(t["amount"]) * factor)})
    return transfers, withholdings


def build_pagos(pd: dict) -> etree._Element:
    pagos = etree.Element(P("Pagos"), Version="2.0", nsmap={"pago20": NS_PAGO})
    totales = etree.SubElement(pagos, P("Totales"))
    pago = etree.Element(P("Pago"))
    _set(pago, {"FechaPago": pd["payment_date"], "FormaDePagoP": pd["payment_form"], "MonedaP": "MXN",
                "TipoCambioP": "1", "Monto": fmt_money(D(pd["amount"])), "NumOperacion": pd.get("operation_number")})
    agg_t: dict[tuple, dict] = {}
    agg_w: dict[str, Decimal] = {}
    for doc in pd["documents"]:
        dr = etree.SubElement(pago, P("DoctoRelacionado"))
        transfers, withholdings = payment_tax_breakdown(doc)
        obj = "02" if (transfers or withholdings) else "01"
        _set(dr, {"IdDocumento": doc["uuid"].upper(), "Serie": doc.get("series"), "Folio": doc.get("folio"),
                  "MonedaDR": "MXN", "EquivalenciaDR": "1", "NumParcialidad": doc["installment"],
                  "ImpSaldoAnt": fmt_money(D(doc["previous_balance"])), "ImpPagado": fmt_money(D(doc["amount_paid"])),
                  "ImpSaldoInsoluto": fmt_money(D(doc["previous_balance"]) - D(doc["amount_paid"])),
                  "ObjetoImpDR": obj})
        if obj == "02":
            idr = etree.SubElement(dr, P("ImpuestosDR"))
            if withholdings:
                rs = etree.SubElement(idr, P("RetencionesDR"))
                for w in withholdings:
                    _set(etree.SubElement(rs, P("RetencionDR")), {
                        "BaseDR": f"{w['base']:.6f}", "ImpuestoDR": w["tax"], "TipoFactorDR": "Tasa",
                        "TasaOCuotaDR": w["rate"], "ImporteDR": f"{w['amount']:.6f}"})
                    agg_w[w["tax"]] = agg_w.get(w["tax"], Decimal(0)) + w["amount"]
            if transfers:
                ts = etree.SubElement(idr, P("TrasladosDR"))
                for t in transfers:
                    _set(etree.SubElement(ts, P("TrasladoDR")), {
                        "BaseDR": f"{t['base']:.6f}", "ImpuestoDR": t["tax"], "TipoFactorDR": t["factor"],
                        "TasaOCuotaDR": t["rate"], "ImporteDR": None if t["amount"] is None else f"{t['amount']:.6f}"})
                    k = (t["tax"], t["factor"], t["rate"])
                    a = agg_t.setdefault(k, {"base": Decimal(0), "amount": None if t["amount"] is None else Decimal(0)})
                    a["base"] += t["base"]
                    if t["amount"] is not None:
                        a["amount"] += t["amount"]
    if agg_t or agg_w:
        ip = etree.SubElement(pago, P("ImpuestosP"))
        if agg_w:
            rp = etree.SubElement(ip, P("RetencionesP"))
            for tax, amt in sorted(agg_w.items()):
                _set(etree.SubElement(rp, P("RetencionP")), {"ImpuestoP": tax, "ImporteP": f"{amt:.6f}"})
        if agg_t:
            tp = etree.SubElement(ip, P("TrasladosP"))
            for (tax, factor, rate), a in sorted(agg_t.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2] or "")):
                _set(etree.SubElement(tp, P("TrasladoP")), {
                    "BaseP": f"{a['base']:.6f}", "ImpuestoP": tax, "TipoFactorP": factor, "TasaOCuotaP": rate,
                    "ImporteP": None if a["amount"] is None else f"{a['amount']:.6f}"})
    # Totales
    tot = {"MontoTotalPagos": fmt_money(D(pd["amount"]))}
    for (tax, factor, rate), a in agg_t.items():
        if tax != "002":
            continue
        if factor == "Exento":
            tot["TotalTrasladosBaseIVAExento"] = fmt_money(a["base"])
        else:
            suffix = {"0.160000": "16", "0.080000": "8", "0.000000": "0"}.get(rate)
            if suffix:
                tot[f"TotalTrasladosBaseIVA{suffix}"] = fmt_money(a["base"])
                tot[f"TotalTrasladosImpuestoIVA{suffix}"] = fmt_money(a["amount"])
    if "002" in agg_w:
        tot["TotalRetencionesIVA"] = fmt_money(agg_w["002"])
    if "001" in agg_w:
        tot["TotalRetencionesISR"] = fmt_money(agg_w["001"])
    _set(totales, tot)
    pagos.append(pago)
    return pagos


def seal_cfdi(root: etree._Element, private_key) -> tuple[bytes, str]:
    cadena = cadena_original(root)
    root.set("Sello", sign(cadena, private_key))
    xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    return xml, cadena


def add_tfd(xml_bytes: bytes, tfd_attrs: dict) -> bytes:
    root = etree.fromstring(xml_bytes)
    comp = root.find(C("Complemento"))
    if comp is None:
        comp = etree.SubElement(root, C("Complemento"))
    tfd = etree.SubElement(comp, f"{{{NS_TFD}}}TimbreFiscalDigital", nsmap={"tfd": NS_TFD})
    tfd.set(f"{{{NS_XSI}}}schemaLocation", SCHEMA_TFD)
    for k in ("Version", "UUID", "FechaTimbrado", "RfcProvCertif", "SelloCFD", "NoCertificadoSAT", "SelloSAT"):
        tfd.set(k, tfd_attrs[k])
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def parse_tfd(xml_bytes: bytes) -> dict:
    root = etree.fromstring(xml_bytes)
    tfd = root.find(f".//{{{NS_TFD}}}TimbreFiscalDigital")
    out = dict(tfd.attrib) if tfd is not None else {}
    out.pop(f"{{{NS_XSI}}}schemaLocation", None)
    out["NoCertificado"] = root.get("NoCertificado")
    out["Sello"] = root.get("Sello")
    out["Fecha"] = root.get("Fecha")
    return out


def tfd_cadena(tfd: dict) -> str:
    return "||" + "|".join([tfd.get("Version", "1.1"), tfd["UUID"], tfd["FechaTimbrado"], tfd["RfcProvCertif"],
                            tfd["SelloCFD"], tfd["NoCertificadoSAT"]]) + "||"


__all__ = ["build_cfdi", "seal_cfdi", "cadena_original", "add_tfd", "parse_tfd", "verify_seal",
           "load_certificate", "certificate_number", "certificate_rfc", "load_private_key", "q2"]
