"""Representación impresa del CFDI (PDF) generada a partir del snapshot contable congelado."""
from __future__ import annotations

import io
from decimal import Decimal

from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

VIOLET = colors.HexColor("#6D28D9")
CYAN = colors.HexColor("#06B6D4")
SLATE = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#64748B")
LIGHT = colors.HexColor("#F8FAFC")
BORDER = colors.HexColor("#E2E8F0")
CORAL = colors.HexColor("#F43F5E")

TIPO = {"I": "FACTURA (INGRESO)", "E": "NOTA DE CRÉDITO (EGRESO)", "P": "RECIBO ELECTRÓNICO DE PAGO"}
IMP = {"001": "ISR", "002": "IVA", "003": "IEPS"}

st_base = ParagraphStyle("b", fontName="Helvetica", fontSize=7.5, leading=9.5, textColor=SLATE)
st_small = ParagraphStyle("s", parent=st_base, fontSize=6.3, leading=7.8, textColor=MUTED)
st_mono = ParagraphStyle("m", parent=st_base, fontName="Courier", fontSize=5.6, leading=6.8, textColor=SLATE)
st_label = ParagraphStyle("l", parent=st_base, fontName="Helvetica-Bold", fontSize=6.5, textColor=MUTED, leading=8)
st_h = ParagraphStyle("h", parent=st_base, fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=VIOLET)
st_right = ParagraphStyle("r", parent=st_base, alignment=TA_RIGHT)


def pct(rate) -> str:
    return f"{(Decimal(str(rate)) * 100).normalize():f}%"


def money(v) -> str:
    return f"${Decimal(str(v)):,.2f}"


def _p(t, s=st_base):
    return Paragraph(str(t if t is not None else "").replace("&", "&amp;").replace("<", "&lt;"), s)


def _kv(label, value):
    return [Paragraph(label.upper(), st_label), _p(value)]


def _qr(data: str, size=30 * mm) -> Drawing:
    w = QrCodeWidget(data)
    b = w.getBounds()
    d = Drawing(size, size, transform=[size / (b[2] - b[0]), 0, 0, size / (b[3] - b[1]), 0, 0])
    d.add(w)
    return d


def sat_qr_url(snap: dict) -> str:
    c = snap["cfdi"]
    tot = Decimal(snap["totales"]["total"])
    return ("https://verificacfdi.facturaelectronica.sat.gob.mx/default.aspx?"
            f"id={c['uuid']}&re={snap['emisor']['rfc']}&rr={snap['receptor']['rfc']}"
            f"&tt={tot:.6f}&fe={c['sello_cfd'][-8:]}")


def render_pdf(snap: dict, cancelled: bool = False) -> bytes:
    buf = io.BytesIO()
    c, e, r, t = snap["cfdi"], snap["emisor"], snap["receptor"], snap["totales"]

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(VIOLET)
        canvas.rect(0, LETTER[1] - 6, LETTER[0], 6, stroke=0, fill=1)
        canvas.setFillColor(CYAN)
        canvas.rect(0, LETTER[1] - 8, LETTER[0] * 0.35, 2, stroke=0, fill=1)
        canvas.setFont("Helvetica", 6.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(14 * mm, 9 * mm, "Este documento es una representación impresa de un CFDI 4.0")
        canvas.drawRightString(LETTER[0] - 14 * mm, 9 * mm, f"Folio fiscal {c['uuid']}  ·  Página {doc.page}")
        if cancelled:
            canvas.setFillColor(CORAL)
            canvas.setFillAlpha(0.13)
            canvas.setFont("Helvetica-Bold", 92)
            canvas.translate(LETTER[0] / 2, LETTER[1] / 2)
            canvas.rotate(35)
            canvas.drawCentredString(0, 0, "CANCELADO")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=f"CFDI {c['uuid']}", author=e["nombre"])
    W = LETTER[0] - 28 * mm
    story = []

    # Encabezado
    left = [Paragraph(e.get("trade_name") or e["nombre"], st_h), _p(e["nombre"]),
            _p(f"RFC: {e['rfc']}"), _p(f"Régimen: {e['regimen']} - {e.get('regimen_desc', '')}"),
            _p(f"Lugar de expedición (CP): {c['lugar_expedicion']}")]
    if e.get("address"):
        left.append(_p(e["address"], st_small))
    contact = " · ".join(x for x in (e.get("email"), e.get("phone")) if x)
    if contact:
        left.append(_p(contact, st_small))
    serie_folio = f"{c.get('series') or ''}-{c.get('folio') or ''}".strip("-")
    right = Table([
        [Paragraph(f"<b>{TIPO.get(c['type'], c['type'])}</b>", ParagraphStyle("t", parent=st_base, textColor=colors.white, fontSize=8.5))],
        [Table([_kv("Serie-Folio", serie_folio), _kv("Folio fiscal (UUID)", c["uuid"]),
                _kv("Fecha de emisión", c["fecha"]), _kv("Fecha de certificación", c["fecha_timbrado"]),
                _kv("No. certificado emisor", c["no_certificado"]), _kv("No. certificado SAT", c["no_certificado_sat"])],
               colWidths=[27 * mm, 50 * mm], style=[("VALIGN", (0, 0), (-1, -1), "TOP"),
                                                     ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                                                     ("TOPPADDING", (0, 0), (-1, -1), 1.5)])],
    ], colWidths=[80 * mm], style=[("BACKGROUND", (0, 0), (0, 0), VIOLET), ("BACKGROUND", (0, 1), (0, 1), LIGHT),
                                   ("BOX", (0, 0), (-1, -1), 0.5, BORDER), ("LEFTPADDING", (0, 0), (-1, -1), 6)])
    story.append(Table([[left, right]], colWidths=[W - 82 * mm, 82 * mm],
                       style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (0, 0), 0)]))
    story.append(Spacer(1, 5 * mm))

    # Receptor + datos de pago
    rec = Table([
        [Paragraph("RECEPTOR", st_label), "", Paragraph("CONDICIONES", st_label), ""],
        _kv("Nombre", r["nombre"]) + _kv("Uso CFDI", f"{r['uso']} - {r.get('uso_desc', '')}"),
        _kv("RFC", r["rfc"]) + _kv("Forma de pago", c.get("forma_pago_desc") or c.get("forma_pago") or "N/A"),
        _kv("Domicilio fiscal (CP)", r["cp"]) + _kv("Método de pago", c.get("metodo_pago_desc") or c.get("metodo_pago") or "N/A"),
        _kv("Régimen fiscal", f"{r['regimen']} - {r.get('regimen_desc', '')}") + _kv("Moneda / Exportación", f"{c.get('moneda')} · {c.get('exportacion')}"),
    ], colWidths=[28 * mm, 70 * mm, 28 * mm, W - 126 * mm])
    rec.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, BORDER), ("BACKGROUND", (0, 0), (-1, 0), LIGHT),
                             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                             ("TOPPADDING", (0, 0), (-1, -1), 2)]))
    story.append(rec)
    if c.get("related_uuids"):
        story.append(Spacer(1, 2 * mm))
        story.append(_p(f"CFDI relacionados (tipo {c.get('related_type')}): {', '.join(c['related_uuids'])}", st_small))
    if c.get("global_info"):
        gi = c["global_info"]
        story.append(_p(f"Información global: periodicidad {gi.get('periodicity')} · meses {gi.get('months')} · año {gi.get('year')}", st_small))
    story.append(Spacer(1, 4 * mm))

    # Conceptos
    head = ["Clave SAT", "Cant.", "Unidad", "Descripción", "P. unitario", "Desc.", "Importe"]
    rows = [[Paragraph(f"<b>{h}</b>", ParagraphStyle("hh", parent=st_base, textColor=colors.white, fontSize=7)) for h in head]]
    for it in snap["conceptos"]:
        taxes = "; ".join(
            f"{IMP.get(x['tax'], x['tax'])} {x['factor']}{(' ' + pct(x['rate'])) if x.get('rate') else ''}"
            f"{(' ' + money(x['amount'])) if x.get('amount') else ''}"
            for x in it.get("traslados", []) + [dict(y, factor='Ret.') for y in it.get("retenciones", [])]
        )
        desc = f"{it['descripcion']}"
        if it.get("no_identificacion"):
            desc += f"<br/><font color='#64748B' size='6'>SKU {it['no_identificacion']} · ObjetoImp {it['objeto_imp']}</font>"
        if taxes:
            desc += f"<br/><font color='#64748B' size='6'>{taxes}</font>"
        rows.append([_p(it["clave_prod_serv"]), _p(it["cantidad"]), _p(f"{it['clave_unidad']} {it.get('unidad') or ''}"),
                     Paragraph(desc, st_base), Paragraph(money(it["valor_unitario"]), st_right),
                     Paragraph(money(it.get("descuento") or 0), st_right), Paragraph(money(it["importe"]), st_right)])
    ct = Table(rows, colWidths=[17 * mm, 13 * mm, 19 * mm, W - 116 * mm, 23 * mm, 18 * mm, 26 * mm], repeatRows=1)
    ct.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SLATE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]), ("LINEBELOW", (0, 0), (-1, -1), 0.3, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(ct)
    story.append(Spacer(1, 3 * mm))

    # Pago (complemento)
    if snap.get("pago"):
        pd = snap["pago"]
        prow = [[Paragraph("<b>COMPLEMENTO DE PAGO 2.0</b>", st_label), "", "", ""],
                _kv("Fecha de pago", pd["payment_date"]) + _kv("Forma de pago", pd["payment_form"]),
                _kv("Monto", money(pd["amount"])) + _kv("No. operación", pd.get("operation_number") or "—")]
        for d in pd["documents"]:
            prow.append(_kv("Documento", f"{d['uuid']} ({d.get('series') or ''}-{d.get('folio') or ''})")
                        + _kv("Parcialidad", f"{d['installment']} · saldo ant. {money(d['previous_balance'])} · pagado {money(d['amount_paid'])} · insoluto {money(Decimal(d['previous_balance']) - Decimal(d['amount_paid']))}"))
        pt = Table(prow, colWidths=[24 * mm, 74 * mm, 22 * mm, W - 120 * mm])
        pt.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, BORDER), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(pt)
        story.append(Spacer(1, 3 * mm))

    # Totales
    tot_rows = [["Subtotal", money(t["subtotal"])]]
    if Decimal(t.get("descuento") or 0) > 0:
        tot_rows.append(["Descuento", f"-{money(t['descuento'])}"])
    for x in t.get("traslados", []):
        if x.get("amount") is not None:
            tot_rows.append([f"{IMP.get(x['tax'])} trasladado {pct(x['rate'])}", money(x["amount"])])
    for x in t.get("retenciones", []):
        tot_rows.append([f"{IMP.get(x['tax'])} retenido", f"-{money(x['amount'])}"])
    tot_rows.append(["TOTAL", money(t["total"])])
    tt = Table([[_p(a), Paragraph(b, st_right)] for a, b in tot_rows], colWidths=[38 * mm, 30 * mm])
    tt.setStyle(TableStyle([("LINEABOVE", (0, -1), (-1, -1), 1, VIOLET), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                            ("BACKGROUND", (0, -1), (-1, -1), LIGHT), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    letra = Paragraph(f"<b>Importe con letra:</b> {t.get('total_letra', '')}", st_base)
    story.append(Table([[letra, tt]], colWidths=[W - 70 * mm, 70 * mm], style=[("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(Spacer(1, 5 * mm))

    # Sellos + QR
    sellos = [
        Paragraph("SELLO DIGITAL DEL CFDI", st_label), Paragraph(c["sello_cfd"], st_mono), Spacer(1, 2),
        Paragraph("SELLO DIGITAL DEL SAT", st_label), Paragraph(c["sello_sat"], st_mono), Spacer(1, 2),
        Paragraph("CADENA ORIGINAL DEL COMPLEMENTO DE CERTIFICACIÓN DIGITAL DEL SAT", st_label),
        Paragraph(c["cadena_tfd"], st_mono), Spacer(1, 2),
        _p(f"RFC del proveedor de certificación: {c['rfc_prov_certif']}", st_small),
    ]
    story.append(KeepTogether(Table([[_qr(sat_qr_url(snap)), sellos]], colWidths=[34 * mm, W - 34 * mm],
                                    style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
                                           ("TOPPADDING", (0, 0), (-1, -1), 4)])))
    if cancelled and snap.get("cancelacion"):
        story.append(Spacer(1, 3 * mm))
        cx = snap["cancelacion"]
        story.append(_p(f"CFDI CANCELADO el {cx.get('fecha')} · Motivo {cx.get('motivo')}"
                        + (f" · Sustituido por {cx['sustituto']}" if cx.get("sustituto") else ""),
                        ParagraphStyle("cx", parent=st_base, textColor=CORAL, fontName="Helvetica-Bold")))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
