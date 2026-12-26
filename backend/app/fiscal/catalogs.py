"""Catálogos SAT CFDI 4.0 (Anexo 20). Subconjuntos curados para operación diaria.

c_ClaveProdServ (~52 mil claves) y c_CodigoPostal (~95 mil) no se embeben completos:
ClaveProdServ acepta cualquier clave de 8 dígitos (con advertencia si no es de la lista sugerida)
y los CP se validan contra la tabla sat_postal_codes cuando está cargada
(scripts/load_postal_codes.py).
"""
from __future__ import annotations

from decimal import Decimal

# clave: (descripción, aplica_fisica, aplica_moral)
REGIMENES: dict[str, tuple[str, bool, bool]] = {
    "601": ("General de Ley Personas Morales", False, True),
    "603": ("Personas Morales con Fines no Lucrativos", False, True),
    "605": ("Sueldos y Salarios e Ingresos Asimilados a Salarios", True, False),
    "606": ("Arrendamiento", True, False),
    "607": ("Régimen de Enajenación o Adquisición de Bienes", True, False),
    "608": ("Demás ingresos", True, False),
    "610": ("Residentes en el Extranjero sin Establecimiento Permanente en México", True, True),
    "611": ("Ingresos por Dividendos (socios y accionistas)", True, False),
    "612": ("Personas Físicas con Actividades Empresariales y Profesionales", True, False),
    "614": ("Ingresos por intereses", True, False),
    "615": ("Régimen de los ingresos por obtención de premios", True, False),
    "616": ("Sin obligaciones fiscales", True, False),
    "620": ("Sociedades Cooperativas de Producción que optan por diferir sus ingresos", False, True),
    "621": ("Incorporación Fiscal", True, False),
    "622": ("Actividades Agrícolas, Ganaderas, Silvícolas y Pesqueras", False, True),
    "623": ("Opcional para Grupos de Sociedades", False, True),
    "624": ("Coordinados", False, True),
    "625": ("Actividades Empresariales con ingresos a través de Plataformas Tecnológicas", True, False),
    "626": ("Régimen Simplificado de Confianza", True, True),
}

_EMPRESARIAL = ["601", "603", "606", "612", "620", "621", "622", "623", "624", "625", "626"]
_DEDUCCIONES = ["605", "606", "608", "611", "612", "614", "607", "615", "625"]
_SIN_EFECTOS = ["601", "603", "605", "606", "608", "610", "611", "612", "614", "616", "620", "621",
                "622", "623", "624", "607", "615", "625", "626"]

# clave: (descripción, fisica, moral, regímenes receptores permitidos)
USOS_CFDI: dict[str, tuple[str, bool, bool, list[str]]] = {
    "G01": ("Adquisición de mercancías", True, True, _EMPRESARIAL),
    "G02": ("Devoluciones, descuentos o bonificaciones", True, True, _EMPRESARIAL),
    "G03": ("Gastos en general", True, True, _EMPRESARIAL),
    "I01": ("Construcciones", True, True, _EMPRESARIAL),
    "I02": ("Mobiliario y equipo de oficina por inversiones", True, True, _EMPRESARIAL),
    "I03": ("Equipo de transporte", True, True, _EMPRESARIAL),
    "I04": ("Equipo de cómputo y accesorios", True, True, _EMPRESARIAL),
    "I05": ("Dados, troqueles, moldes, matrices y herramental", True, True, _EMPRESARIAL),
    "I06": ("Comunicaciones telefónicas", True, True, _EMPRESARIAL),
    "I07": ("Comunicaciones satelitales", True, True, _EMPRESARIAL),
    "I08": ("Otra maquinaria y equipo", True, True, _EMPRESARIAL),
    "D01": ("Honorarios médicos, dentales y gastos hospitalarios", True, False, _DEDUCCIONES),
    "D02": ("Gastos médicos por incapacidad o discapacidad", True, False, _DEDUCCIONES),
    "D03": ("Gastos funerales", True, False, _DEDUCCIONES),
    "D04": ("Donativos", True, False, _DEDUCCIONES),
    "D05": ("Intereses reales efectivamente pagados por créditos hipotecarios (casa habitación)", True, False, _DEDUCCIONES),
    "D06": ("Aportaciones voluntarias al SAR", True, False, _DEDUCCIONES),
    "D07": ("Primas por seguros de gastos médicos", True, False, _DEDUCCIONES),
    "D08": ("Gastos de transportación escolar obligatoria", True, False, _DEDUCCIONES),
    "D09": ("Depósitos en cuentas para el ahorro, primas con base en planes de pensiones", True, False, _DEDUCCIONES),
    "D10": ("Pagos por servicios educativos (colegiaturas)", True, False, _DEDUCCIONES),
    "S01": ("Sin efectos fiscales", True, True, _SIN_EFECTOS),
    "CP01": ("Pagos", True, True, _SIN_EFECTOS),
    "CN01": ("Nómina", True, False, ["605"]),
}

FORMAS_PAGO: dict[str, str] = {
    "01": "Efectivo",
    "02": "Cheque nominativo",
    "03": "Transferencia electrónica de fondos",
    "04": "Tarjeta de crédito",
    "05": "Monedero electrónico",
    "06": "Dinero electrónico",
    "08": "Vales de despensa",
    "12": "Dación en pago",
    "13": "Pago por subrogación",
    "14": "Pago por consignación",
    "15": "Condonación",
    "17": "Compensación",
    "23": "Novación",
    "24": "Confusión",
    "25": "Remisión de deuda",
    "26": "Prescripción o caducidad",
    "27": "A satisfacción del acreedor",
    "28": "Tarjeta de débito",
    "29": "Tarjeta de servicios",
    "30": "Aplicación de anticipos",
    "31": "Intermediario pagos",
    "99": "Por definir",
}

METODOS_PAGO = {"PUE": "Pago en una sola exhibición", "PPD": "Pago en parcialidades o diferido"}

TIPOS_COMPROBANTE = {"I": "Ingreso", "E": "Egreso", "P": "Pago"}

OBJETOS_IMPUESTO = {
    "01": "No objeto de impuesto",
    "02": "Sí objeto de impuesto",
    "03": "Sí objeto del impuesto y no obligado al desglose",
    "04": "Sí objeto del impuesto y no causa impuesto",
}

TASAS_IVA = {
    "0.160000": "IVA 16%",
    "0.080000": "IVA 8% (región fronteriza)",
    "0.000000": "IVA 0%",
    "EXENTO": "Exento de IVA",
}

TASAS_IEPS = ["0.030000", "0.060000", "0.070000", "0.080000", "0.090000", "0.250000", "0.265000",
              "0.300000", "0.500000", "0.530000", "1.600000"]
TASAS_RET_ISR = {"0.100000": "ISR 10% (honorarios / arrendamiento)", "0.012500": "ISR 1.25% (RESICO)"}
TASAS_RET_IVA = {"0.106667": "IVA retenido 2/3 (10.6667%)", "0.040000": "IVA retenido 4% (autotransporte)",
                 "0.060000": "IVA retenido 6% (subcontratación)", "0.160000": "IVA retenido 16%"}

TIPOS_RELACION = {
    "01": "Nota de crédito de los documentos relacionados",
    "02": "Nota de débito de los documentos relacionados",
    "03": "Devolución de mercancía sobre facturas o traslados previos",
    "04": "Sustitución de los CFDI previos",
    "05": "Traslados de mercancías facturados previamente",
    "06": "Factura generada por los traslados previos",
    "07": "CFDI por aplicación de anticipo",
}

MOTIVOS_CANCELACION = {
    "01": "Comprobante emitido con errores con relación",
    "02": "Comprobante emitido con errores sin relación",
    "03": "No se llevó a cabo la operación",
    "04": "Operación nominativa relacionada en una factura global",
}

PERIODICIDAD = {"01": "Diario", "02": "Semanal", "03": "Quincenal", "04": "Mensual", "05": "Bimestral"}

MONEDAS = {"MXN": "Peso Mexicano", "USD": "Dólar americano", "EUR": "Euro"}

CLAVES_UNIDAD: dict[str, str] = {
    "H87": "Pieza",
    "E48": "Unidad de servicio",
    "ACT": "Actividad",
    "C62": "Uno",
    "KGM": "Kilogramo",
    "GRM": "Gramo",
    "LTR": "Litro",
    "MLT": "Mililitro",
    "MTR": "Metro",
    "MTK": "Metro cuadrado",
    "MTQ": "Metro cúbico",
    "XBX": "Caja",
    "XPK": "Paquete",
    "SET": "Conjunto",
    "PR": "Par",
    "HUR": "Hora",
    "DAY": "Día",
    "WEE": "Semana",
    "MON": "Mes",
    "ANN": "Año",
    "A9": "Tarifa",
    "XUN": "Unidad",
    "KT": "Kit",
    "TNE": "Tonelada",
    "LO": "Lote",
}

CLAVES_PROD_SERV: dict[str, str] = {
    "01010101": "No existe en el catálogo",
    "84111506": "Servicios de facturación",
    "80101500": "Servicios de consultoría de negocios y administración corporativa",
    "80101504": "Servicios de asesoramiento sobre planificación estratégica",
    "80111600": "Servicios de personal temporal",
    "81111500": "Ingeniería de software o hardware",
    "81111800": "Servicios de sistemas y administración de componentes de sistemas",
    "81112100": "Servicios de internet",
    "81112200": "Mantenimiento y soporte de software",
    "81161700": "Servicios de telecomunicaciones",
    "43231500": "Software funcional específico de la empresa",
    "43211500": "Computadores",
    "43211700": "Dispositivos informáticos de entrada de datos",
    "43191500": "Dispositivos de comunicación personal",
    "82101500": "Publicidad impresa",
    "82101600": "Publicidad difundida",
    "82141500": "Servicios de diseño artístico",
    "84111500": "Servicios contables",
    "84111600": "Servicios de auditoría",
    "84111700": "Finanzas corporativas",
    "85121800": "Laboratorios médicos",
    "85101500": "Centros de salud",
    "86101700": "Servicios de capacitación vocacional no científica",
    "86121500": "Escuelas primarias y secundarias",
    "86132000": "Servicios de capacitación en administración",
    "90101500": "Establecimientos para comer y beber",
    "90101501": "Restaurantes",
    "90111500": "Hoteles y moteles y pensiones",
    "78101800": "Transporte de carga por carretera",
    "78111800": "Transporte de pasajeros por carretera",
    "72101500": "Servicios de apoyo para la construcción",
    "72151500": "Servicios de sistemas eléctricos",
    "73151500": "Servicios de apoyo a la fabricación",
    "76111500": "Servicios de limpieza de edificios generales y de oficinas",
    "80131500": "Alquiler y arrendamiento de propiedades o edificaciones",
    "80141600": "Actividades de ventas y promoción de negocios",
    "50202300": "Bebidas no alcohólicas",
    "50181900": "Pan y galletas y pastelitos dulces",
    "50192100": "Botanas",
    "50201700": "Café y té",
    "53101600": "Faldas y blusas",
    "53102500": "Accesorios de vestir",
    "53111600": "Zapatos",
    "44121600": "Suministros de escritorio",
    "44103100": "Suministros para impresora, fax y fotocopiadora",
    "47131700": "Suministros para aseos y limpieza",
    "51101500": "Medicamentos antiinfecciosos",
    "52141500": "Aparatos electrodomésticos de cocina",
    "56101500": "Muebles",
    "60121000": "Arte y suministros de manualidades",
    "25172500": "Neumáticos y cámaras de neumáticos",
    "15101500": "Petróleo y destilados",
}

MESES = {f"{m:02d}": n for m, n in enumerate(
    ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre",
     "Octubre", "Noviembre", "Diciembre"], start=1)}


def as_options(d: dict) -> list[dict]:
    out = []
    for k, v in d.items():
        label = v[0] if isinstance(v, tuple) else v
        out.append({"value": k, "label": label})
    return out


def catalog_payload() -> dict:
    return {
        "regimenes": [
            {"value": k, "label": v[0], "fisica": v[1], "moral": v[2]} for k, v in REGIMENES.items()
        ],
        "usos_cfdi": [
            {"value": k, "label": v[0], "fisica": v[1], "moral": v[2], "regimenes": v[3]}
            for k, v in USOS_CFDI.items()
        ],
        "formas_pago": as_options(FORMAS_PAGO),
        "metodos_pago": as_options(METODOS_PAGO),
        "tipos_comprobante": as_options(TIPOS_COMPROBANTE),
        "objetos_impuesto": as_options(OBJETOS_IMPUESTO),
        "tasas_iva": as_options(TASAS_IVA),
        "tasas_ieps": [
            {"value": t, "label": f"IEPS {(Decimal(t) * 100).normalize():f}%"} for t in TASAS_IEPS
        ],
        "tasas_ret_isr": as_options(TASAS_RET_ISR),
        "tasas_ret_iva": as_options(TASAS_RET_IVA),
        "tipos_relacion": as_options(TIPOS_RELACION),
        "motivos_cancelacion": as_options(MOTIVOS_CANCELACION),
        "claves_unidad": as_options(CLAVES_UNIDAD),
        "claves_prod_serv": as_options(CLAVES_PROD_SERV),
        "monedas": as_options(MONEDAS),
        "periodicidad": as_options(PERIODICIDAD),
        "meses": as_options(MESES),
    }
