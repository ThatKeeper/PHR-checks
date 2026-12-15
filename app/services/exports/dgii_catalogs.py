"""Catálogos oficiales de los formatos de envío de datos de la DGII (606, 607 y 608).

Fuente: instructivos de llenado publicados por la DGII en dgii.gov.do
(«Llenado y Remisión del Formato de Envío 606», febrero 2026; «Instructivo de Llenado y Envío Formato 607»;
«Instructivo de llenado y envío Formato 608»). Los códigos se escriben con dos dígitos en el TXT.
"""

# 606 — Tipo de bienes y servicios comprados
PURCHASE_CLASSES = {
    "01": "Gastos de personal",
    "02": "Gastos por trabajos, suministros y servicios",
    "03": "Arrendamientos",
    "04": "Gastos de activos fijos",
    "05": "Gastos de representación",
    "06": "Otras deducciones admitidas",
    "07": "Gastos financieros",
    "08": "Gastos extraordinarios",
    "09": "Compras y gastos que formarán parte del costo de venta",
    "10": "Adquisiciones de activos",
    "11": "Gastos de seguros",
}

# 606 — Forma de pago
PURCHASE_PAYMENT_METHODS = {
    "01": "Efectivo",
    "02": "Cheques/Transferencias/Depósito",
    "03": "Tarjeta crédito/débito",
    "04": "Compra a crédito",
    "05": "Permuta",
    "06": "Notas de crédito",
    "07": "Mixto",
}

# 606 — Tipo de retención en ISR
ISR_WITHHOLDING_TYPES = {
    "01": "Alquileres",
    "02": "Honorarios por servicios",
    "03": "Otras rentas",
    "04": "Otras rentas (rentas presuntas)",
    "05": "Intereses pagados a personas jurídicas residentes",
    "06": "Intereses pagados a personas físicas residentes",
    "07": "Retención por proveedores del Estado",
    "08": "Juegos telefónicos",
    "09": "Retenciones subsector de ganadería de carne bovina",
}

# 607 — Tipo de ingreso
INCOME_TYPES = {
    "01": "Ingresos por operaciones (no financieros)",
    "02": "Ingresos financieros",
    "03": "Ingresos extraordinarios",
    "04": "Ingresos por arrendamientos",
    "05": "Ingresos por venta de activo depreciable",
    "06": "Otros ingresos",
}

# 607 — Formas de cobro (campos 17 a 23). Código interno → (columna del modelo, nombre oficial)
SALE_COLLECTION_FIELDS = {
    "01": ("paid_cash", "Efectivo"),
    "02": ("paid_bank", "Cheque/Transferencia/Depósito"),
    "03": ("paid_card", "Tarjeta débito/crédito"),
    "04": ("paid_credit", "Venta a crédito"),
    "05": ("paid_gift", "Bonos o certificados de regalo"),
    "06": ("paid_barter", "Permuta"),
    "07": ("paid_other", "Otras formas de ventas"),
}
SALE_PAYMENT_METHODS = {**{k: v[1] for k, v in SALE_COLLECTION_FIELDS.items()}, "08": "Mixto (indicar montos)"}
COLLECTION_COLUMNS = tuple(v[0] for v in SALE_COLLECTION_FIELDS.values())

# 608 — Tipo de anulación
VOID_TYPES = {
    "01": "Deterioro de factura preimpresa",
    "02": "Errores de impresión (factura preimpresa)",
    "03": "Impresión defectuosa",
    "04": "Corrección de la información",
    "05": "Cambio de productos",
    "06": "Devolución de productos",
    "07": "Omisión de productos",
    "08": "Errores en secuencia de NCF",
    "09": "Por cese de operaciones",
    "10": "Pérdida o hurto de talonarios",
}

# Límites de registros por archivo (instructivos)
MAX_RECORDS = {"606": 10_000, "607": 65_000, "608": 4_999}

# Tipos de comprobante (los 3 caracteres iniciales del NCF) con reglas propias
CREDIT_DEBIT_NOTES = {"B03", "B04", "E33", "E34"}       # exigen «NCF o documento modificado»
SELF_ISSUED_PURCHASE = {"B13", "B17", "E43", "E47"}      # gastos menores / pagos al exterior: RNC = el del informante
CREDIT_FISCAL = {"B01", "E31"}                           # crédito fiscal: el cliente debe tener RNC/cédula


def options(catalog: dict[str, str]) -> list[dict]:
    return [{"value": code, "label": f"{code} · {label}"} for code, label in catalog.items()]


def catalogs_payload() -> dict:
    """Listas para la interfaz (un solo lugar donde viven los códigos)."""
    return {
        "purchase_classes": options(PURCHASE_CLASSES),
        "purchase_payment_methods": options(PURCHASE_PAYMENT_METHODS),
        "isr_withholding_types": options(ISR_WITHHOLDING_TYPES),
        "income_types": options(INCOME_TYPES),
        "sale_payment_methods": options(SALE_PAYMENT_METHODS),
        "void_types": options(VOID_TYPES),
        "max_records": MAX_RECORDS,
    }
