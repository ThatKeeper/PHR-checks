// Catálogos oficiales de los formatos 606, 607 y 608 de la DGII (copia de app/services/exports/dgii_catalogs.py;
// una prueba verifica que ambos coinciden). El servidor vuelve a validar todo código recibido.
export const PURCHASE_CLASSES = {
  '01': 'Gastos de personal',
  '02': 'Gastos por trabajos, suministros y servicios',
  '03': 'Arrendamientos',
  '04': 'Gastos de activos fijos',
  '05': 'Gastos de representación',
  '06': 'Otras deducciones admitidas',
  '07': 'Gastos financieros',
  '08': 'Gastos extraordinarios',
  '09': 'Compras y gastos que formarán parte del costo de venta',
  '10': 'Adquisiciones de activos',
  '11': 'Gastos de seguros',
};
export const PURCHASE_PAYMENT_METHODS = {
  '01': 'Efectivo',
  '02': 'Cheques/Transferencias/Depósito',
  '03': 'Tarjeta crédito/débito',
  '04': 'Compra a crédito',
  '05': 'Permuta',
  '06': 'Notas de crédito',
  '07': 'Mixto',
};
export const ISR_WITHHOLDING_TYPES = {
  '01': 'Alquileres',
  '02': 'Honorarios por servicios',
  '03': 'Otras rentas',
  '04': 'Otras rentas (rentas presuntas)',
  '05': 'Intereses pagados a personas jurídicas residentes',
  '06': 'Intereses pagados a personas físicas residentes',
  '07': 'Retención por proveedores del Estado',
  '08': 'Juegos telefónicos',
  '09': 'Retenciones subsector de ganadería de carne bovina',
};
export const INCOME_TYPES = {
  '01': 'Ingresos por operaciones (no financieros)',
  '02': 'Ingresos financieros',
  '03': 'Ingresos extraordinarios',
  '04': 'Ingresos por arrendamientos',
  '05': 'Ingresos por venta de activo depreciable',
  '06': 'Otros ingresos',
};
export const SALE_PAYMENT_METHODS = {
  '01': 'Efectivo',
  '02': 'Cheque/Transferencia/Depósito',
  '03': 'Tarjeta débito/crédito',
  '04': 'Venta a crédito',
  '05': 'Bonos o certificados de regalo',
  '06': 'Permuta',
  '07': 'Otras formas de ventas',
  '08': 'Mixto (indicar montos)',
};
export const SALE_COLLECTIONS = [
  ['paid_cash', 'Efectivo'], ['paid_bank', 'Cheque/Transferencia/Depósito'], ['paid_card', 'Tarjeta débito/crédito'],
  ['paid_credit', 'Venta a crédito'], ['paid_gift', 'Bonos o certificados de regalo'], ['paid_barter', 'Permuta'],
  ['paid_other', 'Otras formas de ventas'],
];
export const VOID_TYPES = {
  '01': 'Deterioro de factura preimpresa',
  '02': 'Errores de impresión (factura preimpresa)',
  '03': 'Impresión defectuosa',
  '04': 'Corrección de la información',
  '05': 'Cambio de productos',
  '06': 'Devolución de productos',
  '07': 'Omisión de productos',
  '08': 'Errores en secuencia de NCF',
  '09': 'Por cese de operaciones',
  '10': 'Pérdida o hurto de talonarios',
};
export const CREDIT_DEBIT_NOTES = ['B03', 'B04', 'E33', 'E34'];

/** Opciones para un <select>, con una primera opción vacía «Sin indicar». */
export const options = (catalog, empty = 'Sin indicar') => [
  ...(empty ? [{ value: '', label: empty }] : []),
  ...Object.entries(catalog).map(([value, label]) => ({ value, label: `${value} · ${label}` })),
];
export const label = (catalog, code) => (code ? `${code} · ${catalog[code] ?? '¿?'}` : '—');
export const isNote = (ncf) => CREDIT_DEBIT_NOTES.includes(String(ncf ?? '').toUpperCase().slice(0, 3));
