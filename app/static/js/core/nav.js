// Mapa de navegación (APPFLOW §2). `phase` indica en qué fase se construye cada sección.
export const NAV = [
  { id: 'dashboard', label: 'Dashboard', icon: 'layout-dashboard', path: '/dashboard', phase: 4,
    description: 'Indicadores, gráficos y alertas del cliente activo.' },
  { id: 'clientes', label: 'Clientes', icon: 'users', path: '/clientes', phase: 3,
    description: 'Empresas cuya contabilidad administras.' },
  { id: 'contabilidad', label: 'Contabilidad', icon: 'calculator', children: [
    { label: 'Ventas', path: '/contabilidad/ventas', phase: 3, description: 'Registro de ventas y facturación.' },
    { label: 'Compras', path: '/contabilidad/compras', phase: 3, description: 'Registro de compras a proveedores.' },
    { label: 'Gastos', path: '/contabilidad/gastos', phase: 3, description: 'Registro de gastos.' },
    { label: 'Inventario', path: '/contabilidad/inventario', phase: 3, description: 'Existencias, kardex y mermas; se mueve solo con compras y ventas.' },
    { label: 'Producción', path: '/contabilidad/produccion', phase: 8, description: 'Lotes: materiales, mano de obra y costo del producto terminado.' },
    { label: 'Por cobrar y por pagar', path: '/contabilidad/creditos', phase: 8, description: 'Ventas y compras a crédito, antigüedad y abonos.' },
    { label: 'Activos fijos', path: '/contabilidad/activos-fijos', phase: 3, description: 'Activos y su depreciación.' },
    { label: 'Pasivos', path: '/contabilidad/pasivos', phase: 3, description: 'Obligaciones y deudas.' },
    { label: 'Patrimonio', path: '/contabilidad/patrimonio', phase: 3, description: 'Partidas de patrimonio.' },
    { label: 'Catálogo de cuentas', path: '/contabilidad/cuentas', phase: 8, description: 'Cuentas contables, plantilla de manufactura y resumen por cuenta.' },
  ] },
  { id: 'finanzas', label: 'Finanzas', icon: 'landmark', children: [
    { label: 'Estados financieros', path: '/finanzas/estados-financieros', phase: 3, description: 'Estado de resultados y balance general.' },
    { label: 'Flujo de caja', path: '/finanzas/flujo-de-caja', phase: 3, description: 'Entradas, salidas y saldos del período.' },
  ] },
  { id: 'impuestos', label: 'Impuestos DGII', icon: 'receipt', children: [
    { label: 'Resumen de impuestos', path: '/impuestos', phase: 3, description: 'ITBIS por pagar e ISR estimado.' },
    { label: 'Formatos 606 · 607 · 608', path: '/impuestos/formatos', phase: 7, description: 'TXT para la DGII, Excel de control e importación.' },
    { label: 'Comprobantes anulados', path: '/impuestos/anulados', phase: 7, description: 'NCF anulados (formato 608).' },
    { label: 'Contribuyentes', path: '/impuestos/contribuyentes', phase: 7, description: 'Directorio de RNC y nombres.' },
  ] },
  { id: 'documentos', label: 'Documentos', icon: 'folder', children: [
    { label: 'Archivo documental', path: '/documentos/archivo', phase: 5, description: 'Documentos por cliente y categoría.' },
    { label: 'Escáner', path: '/documentos/escaner', phase: 5, description: 'Captura de páginas y generación de PDF.' },
  ] },
  { id: 'cotizaciones', label: 'Cotizaciones', icon: 'file-text', path: '/cotizaciones', phase: 3,
    description: 'Cotizaciones asociadas a un cliente.' },
  { id: 'configuracion', label: 'Configuración', icon: 'sliders-horizontal', path: '/configuracion', phase: 1,
    description: 'Sesiones, dispositivos y ajustes de la cuenta.' },
];

// Lista plana de rutas con su grupo e icono.
export const ROUTES = NAV.flatMap((item) =>
  item.children
    ? item.children.map((c) => ({ ...c, group: item.label, groupId: item.id, icon: item.icon, title: c.label }))
    : [{ ...item, group: null, groupId: null, title: item.label }],
);

export const DEFAULT_PATH = '/dashboard';
