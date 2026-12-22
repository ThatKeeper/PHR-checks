"""Inventario conectado a la contabilidad: toda entrada o salida deja un movimiento en el kardex.

Costo promedio ponderado. Los cambios se acumulan en un `Ledger` por artículo (existencia y valor) y se comprueban al
FINAL, de modo que editar una compra (deshacer la anterior + aplicar la nueva) no falla por un paso intermedio.
Nada hace commit aquí: corre dentro de la misma transacción que la venta, la compra o la orden de producción.
"""
import re
import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, ValidationFailed
from app.models import InventoryItem, InventoryMovement, ProductionOrder, Settlement, Transaction, TransactionLine
from app.services import audit
from app.services.accounting.money import ZERO, D, date_filters, q2, scalar_sum
from app.services.exports.dgii_catalogs import CREDIT_DEBIT_NOTES

COST = Decimal("0.000001")
CREDIT_NOTES = ("B04", "E34")
NOUN = {"merchandise": "ART", "raw_material": "MP", "packaging": "EMP", "in_process": "PP", "finished": "PT", "in_transit": "TR"}
assert set(CREDIT_NOTES) <= set(CREDIT_DEBIT_NOTES)


def qc(value: Decimal) -> Decimal:
    return Decimal(value).quantize(COST, rounding=ROUND_HALF_UP)


def fmt(value: Decimal) -> str:
    return f"{Decimal(value).normalize():f}"


class StockShortage(ValidationFailed):
    """La existencia quedaría negativa. Código propio: el escáner ofrece cubrir lo que falta con un ajuste."""

    code = "stock_shortage"


class Ledger:
    """Estado de trabajo de los artículos tocados por una operación."""

    def __init__(self, db: Session, client_id: uuid.UUID, item_ids):
        ids = sorted({i for i in item_ids if i}, key=str)
        self.db, self.client_id = db, client_id
        # Bloqueo por fila y en orden fijo: dos ventas simultáneas no descuentan dos veces la misma existencia.
        rows = db.scalars(select(InventoryItem).where(InventoryItem.client_id == client_id, InventoryItem.id.in_(ids))
                          .order_by(InventoryItem.id).with_for_update().execution_options(populate_existing=True)) if ids else []
        self.items = {i.id: i for i in rows}
        self.qty = {i.id: Decimal(i.quantity) for i in self.items.values()}
        self.value = {i.id: Decimal(i.quantity) * Decimal(i.unit_cost) for i in self.items.values()}
        self.cost = {i.id: Decimal(i.unit_cost) for i in self.items.values()}

    def _shift(self, item_id, quantity: Decimal, total: Decimal) -> None:
        self.qty[item_id] += quantity
        self.value[item_id] += total
        if self.qty[item_id] > 0 and self.value[item_id] >= 0:
            self.cost[item_id] = self.value[item_id] / self.qty[item_id]

    def undo(self, movements) -> None:
        for m in movements:
            self._shift(m.item_id, -Decimal(m.quantity), -Decimal(m.total_cost))

    def move(self, item_id, *, kind: str, quantity: Decimal, when: date, total: Decimal | None = None,
             transaction_id=None, production_id=None, notes: str | None = None) -> InventoryMovement:
        """`quantity` con signo. Sin `total`, se valora al costo promedio del momento."""
        cost = self.cost[item_id]
        signed_total = q2(quantity * cost) if total is None else q2(total)
        self._shift(item_id, quantity, quantity * cost if total is None else signed_total)
        row = InventoryMovement(client_id=self.client_id, item_id=item_id, transaction_id=transaction_id, production_id=production_id,
                                movement_date=when, kind=kind, quantity=quantity, unit_cost=qc(abs(signed_total / quantity)) if total is not None else qc(cost),
                                total_cost=signed_total, notes=notes)
        self.db.add(row)
        return row

    def close(self, field: str = "lines") -> None:
        for item_id, item in self.items.items():
            qty = self.qty[item_id]
            if qty < 0:
                short = f"{fmt(-qty)} {item.unit}"
                raise StockShortage(field, f"No hay existencia suficiente de «{item.name}»: faltan {short}. "
                                           "Registra primero la compra o ajusta la existencia en Inventario.")
            item.quantity, item.unit_cost = qty, qc(max(self.cost[item_id], Decimal(0)))
        self.db.flush()


# ---------------------------------------------------------------- artículos
def next_code(db: Session, client_id: uuid.UUID, category: str = "merchandise") -> str:
    """Siguiente código libre: ART-0001, MP-0001…"""
    prefix = NOUN[category]
    codes = db.scalars(select(InventoryItem.code).where(InventoryItem.client_id == client_id, InventoryItem.code.like(f"{prefix}-%")))
    used = [int(m.group(1)) for c in codes if (m := re.fullmatch(rf"{prefix}-(\d{{1,9}})", c))]
    return f"{prefix}-{max(used, default=0) + 1:04d}"


def match_item(db: Session, client_id: uuid.UUID, text: str) -> InventoryItem | None:
    key = " ".join(text.split()).lower()
    return db.scalar(select(InventoryItem).where(
        InventoryItem.client_id == client_id, InventoryItem.archived_at.is_(None),
        or_(func.lower(InventoryItem.name) == key, func.lower(InventoryItem.code) == key)).order_by(InventoryItem.code).limit(1))


def new_item(db: Session, client_id: uuid.UUID, name: str, category: str, actor=None) -> InventoryItem:
    item = InventoryItem(client_id=client_id, code=next_code(db, client_id, category), name=" ".join(name.split())[:200], category=category,
                         quantity=Decimal(0), unit_cost=Decimal(0), sale_price=Decimal(0))
    db.add(item)
    db.flush()
    if actor:
        audit.record(db, action="create", entity_type="inventory_item", entity_id=str(item.id), admin_user_id=actor.admin_user_id,
                     client_id=client_id, after=audit.snapshot(item), ip_address=actor.ip_address)
    return item


# ---------------------------------------------------------------- líneas de ventas, compras y gastos
def lines_of(db: Session, client_id: uuid.UUID, tx_ids) -> dict:
    out: dict = {i: [] for i in tx_ids}
    if out:
        for line in db.scalars(select(TransactionLine).where(TransactionLine.client_id == client_id, TransactionLine.transaction_id.in_(list(out)))
                               .order_by(TransactionLine.position)):
            out[line.transaction_id].append(line)
    return out


def _line_dict(line: TransactionLine) -> dict:
    return {"item_id": line.item_id, "description": line.description, "quantity": line.quantity, "unit_price": line.unit_price, "track": bool(line.item_id)}


def same_lines(current: list[TransactionLine], wanted: list[dict]) -> bool:
    """¿Son las líneas que ya tenía? Entonces no se toca el kardex: volver a valorar una venta vieja cambiaría su costo."""
    return len(current) == len(wanted) and all(
        a.item_id == b.get("item_id") and (a.item_id or not b.get("track", True)) and a.description == b["description"]
        and Decimal(a.quantity) == Decimal(b["quantity"]) and qc(a.unit_price) == qc(b["unit_price"]) for a, b in zip(current, wanted))


def sync_transaction(db: Session, tx: Transaction, lines: list[dict] | None, *, actor=None, policy: str = "strict") -> list[str]:
    """Deja las líneas y el kardex de un registro tal como indica `lines` (None = conservar las que tiene).
    `policy` (ventas): qué hacer con lo que falta en el inventario; ver `TransactionIn.stock_policy`.
    Devuelve avisos para la persona."""
    cid = tx.client_id
    current = lines_of(db, cid, [tx.id])[tx.id]
    before = [_line_dict(line) for line in current]
    wanted = before if lines is None else lines
    old = list(db.scalars(select(InventoryMovement).where(InventoryMovement.client_id == cid, InventoryMovement.transaction_id == tx.id)))
    if not wanted and not current and not old:
        return []
    warnings: list[str] = []

    resolved = []
    created: set[uuid.UUID] = set()      # artículos que nacen con esta venta: no tienen existencia que descontar
    # Una venta que ya se cubrió con una entrada propia (existencia inicial o ajuste) se sigue cubriendo al editarla
    covering = policy == "cover" or any(m.kind in ("opening", "adjustment") for m in old)
    known = {line.item_id for line in current if line.item_id}
    for i, line in enumerate(wanted):
        item_id = line.get("item_id")
        track = line.get("track", True)
        if item_id:
            item = db.scalar(select(InventoryItem).where(InventoryItem.client_id == cid, InventoryItem.id == item_id))
            if item is None or (item.archived_at is not None and item_id not in known):
                raise ValidationFailed("lines", f"Línea {i + 1}: el artículo no existe o está archivado.")
        elif track:
            item = match_item(db, cid, line["description"])
            if item is None and tx.type == "purchase":
                item = new_item(db, cid, line["description"], line.get("category") or "merchandise", actor)
                warnings.append(f"Se creó el artículo {item.code} «{item.name}» en el inventario.")
            elif item is None and tx.type == "sale" and policy != "strict":
                item = new_item(db, cid, line["description"], line.get("category") or "merchandise", actor)
                item.sale_price = q2(Decimal(line["unit_price"]))
                created.add(item.id)
                warnings.append(f"Se creó el artículo {item.code} «{item.name}» con existencia 0: no estaba en el inventario. Registra su compra para tener su costo.")
            elif item is None and tx.type == "sale":
                warnings.append(f"«{line['description']}» no está en el inventario: la venta se guardó sin descontar existencia.")
        else:
            item = None
        resolved.append((line, item))

    ledger = Ledger(db, cid, [m.item_id for m in old] + [item.id for _, item in resolved if item])
    ledger.undo(old)
    db.execute(delete(InventoryMovement).where(InventoryMovement.client_id == cid, InventoryMovement.transaction_id == tx.id))
    if lines is not None:
        db.execute(delete(TransactionLine).where(TransactionLine.client_id == cid, TransactionLine.transaction_id == tx.id))

    credit = (tx.ncf or "")[:3].upper() in CREDIT_NOTES   # devolución: el movimiento va al revés
    if tx.type == "sale" and not credit:
        sold: dict[uuid.UUID, Decimal] = {}
        for line, item in resolved:
            if item:
                sold[item.id] = sold.get(item.id, Decimal(0)) + Decimal(line["quantity"])
        for item_id, quantity in sold.items():
            missing = quantity - max(ledger.qty[item_id], Decimal(0))
            if missing <= 0 or not (covering or item_id in created):
                continue
            # La entrada pertenece a esta venta: si se elimina, se deshacen juntas
            ledger.move(item_id, kind="opening" if item_id in created else "adjustment", quantity=missing, when=tx.transaction_date,
                        transaction_id=tx.id, notes="Entrada automática: vendido sin existencia registrada")
            if item_id not in created:
                item = ledger.items[item_id]
                warnings.append(f"A «{item.name}» le faltaban {fmt(missing)} {item.unit}: se cubrieron con un ajuste de inventario.")
    for position, (line, item) in enumerate(resolved):
        quantity, amount = Decimal(line["quantity"]), q2(Decimal(line["quantity"]) * Decimal(line["unit_price"]))
        if lines is not None:
            db.add(TransactionLine(client_id=cid, transaction_id=tx.id, item_id=item.id if item else None, position=position,
                                   description=line["description"], quantity=quantity, unit_price=line["unit_price"], amount=amount))
        if not item:
            continue
        note = f"{tx.ncf or 'Sin NCF'} · {tx.third_party_name}"[:300]
        if tx.type == "sale":
            ledger.move(item.id, kind="sale", quantity=quantity if credit else -quantity, when=tx.transaction_date, transaction_id=tx.id, notes=note)
        else:
            sign = -1 if credit else 1
            ledger.move(item.id, kind="purchase", quantity=sign * quantity, total=sign * amount, when=tx.transaction_date, transaction_id=tx.id, notes=note)
    ledger.close()

    if actor and lines is not None:
        after = [{**{k: line[k] for k in ("description", "quantity", "unit_price")}, "item_id": item.id if item else None} for line, item in resolved]
        audit.record(db, action="update", entity_type="transaction_lines", entity_id=str(tx.id), admin_user_id=actor.admin_user_id,
                     client_id=cid, before={"lines": before}, after={"lines": after}, ip_address=actor.ip_address)
    if lines:
        total = sum((q2(Decimal(line["quantity"]) * Decimal(line["unit_price"])) for line in lines), ZERO)
        billed = abs(D(tx.taxable_amount) + D(tx.exempt_amount))
        if abs(total - billed) > Decimal("1.00"):
            warnings.append(f"Las líneas suman {total:,.2f} y el monto sin ITBIS es {billed:,.2f}: revisa si falta un artículo o hay un descuento.")
    if tx.type == "sale":
        low = [i for i in ledger.items.values() if i.min_stock > 0 and i.quantity <= i.min_stock]
        warnings += [f"Quedan {fmt(i.quantity)} {i.unit} de «{i.name}» (mínimo {fmt(i.min_stock)})." for i in low]
    return warnings


def remove_transaction(db: Session, tx: Transaction) -> None:
    """Al eliminar una venta o compra, el inventario vuelve a como estaba."""
    if db.scalar(select(Settlement.id).where(Settlement.client_id == tx.client_id, Settlement.transaction_id == tx.id).limit(1)):
        raise Conflict("Este registro tiene abonos. Elimínalos primero en Cuentas por cobrar y pagar.", code="has_settlements")
    sync_transaction(db, tx, [])


# ---------------------------------------------------------------- ajustes, mermas y artículos
def record_opening(db: Session, item: InventoryItem) -> None:
    if item.quantity > 0:
        db.add(InventoryMovement(client_id=item.client_id, item_id=item.id, movement_date=date.today(), kind="opening", quantity=item.quantity,
                                 unit_cost=qc(item.unit_cost), total_cost=q2(item.quantity * item.unit_cost), notes="Existencia inicial"))
        db.flush()


def record_manual_change(db: Session, item: InventoryItem, before: Decimal) -> None:
    """La existencia se corrigió a mano desde la ficha del artículo: queda en el kardex como ajuste."""
    delta = Decimal(item.quantity) - Decimal(before)
    if delta:
        db.add(InventoryMovement(client_id=item.client_id, item_id=item.id, movement_date=date.today(), kind="adjustment", quantity=delta,
                                 unit_cost=qc(item.unit_cost), total_cost=q2(delta * item.unit_cost), notes="Corrección manual de la existencia"))
        db.flush()


def adjust(db: Session, item: InventoryItem, *, kind: str, quantity: Decimal, when: date, notes: str | None) -> InventoryMovement:
    ledger = Ledger(db, item.client_id, [item.id])
    row = ledger.move(item.id, kind=kind, quantity=-abs(quantity) if kind == "waste" else quantity, when=when, notes=notes)
    ledger.close("quantity")
    return row


def before_delete_item(db: Session, item: InventoryItem) -> None:
    """Un artículo con compras, ventas, mermas o producción no se borra: rompería la historia."""
    used = db.scalar(select(InventoryMovement.id).where(
        InventoryMovement.client_id == item.client_id, InventoryMovement.item_id == item.id,
        InventoryMovement.kind.not_in(("opening", "adjustment"))).limit(1))
    linked = db.scalar(select(TransactionLine.id).where(TransactionLine.client_id == item.client_id, TransactionLine.item_id == item.id).limit(1))
    if used or linked:
        raise Conflict("Este artículo tiene movimientos de compras, ventas o producción. Archívalo en lugar de eliminarlo.", code="item_in_use")
    db.execute(delete(InventoryMovement).where(InventoryMovement.client_id == item.client_id, InventoryMovement.item_id == item.id))


def kardex(db: Session, item: InventoryItem, limit: int, offset: int) -> dict:
    """Movimientos del más reciente al más antiguo con su saldo (calculado hacia atrás desde la existencia actual)."""
    rows = list(db.scalars(select(InventoryMovement).where(InventoryMovement.client_id == item.client_id, InventoryMovement.item_id == item.id)
                           .order_by(InventoryMovement.movement_date.desc(), InventoryMovement.created_at.desc(), InventoryMovement.id)))
    balance, out = Decimal(item.quantity), []
    for m in rows:
        out.append({"id": m.id, "movement_date": m.movement_date, "kind": m.kind, "quantity": m.quantity, "unit_cost": qc(m.unit_cost),
                    "total_cost": m.total_cost, "balance": balance, "notes": m.notes, "transaction_id": m.transaction_id, "production_id": m.production_id})
        balance -= Decimal(m.quantity)
    return {"items": out[offset:offset + limit], "total": len(out)}


# ---------------------------------------------------------------- producción
def create_production(db: Session, client_id: uuid.UUID, data: dict, actor) -> tuple[ProductionOrder, list[str]]:
    warnings: list[str] = []
    item_id = data.get("item_id")
    if not item_id:
        found = match_item(db, client_id, data["item_name"])
        if found is None:
            found = new_item(db, client_id, data["item_name"], "finished", actor)
            warnings.append(f"Se creó el producto {found.code} «{found.name}» en el inventario.")
        item_id = found.id
    needed: dict[uuid.UUID, Decimal] = {}
    for m in data["materials"]:
        needed[m["item_id"]] = needed.get(m["item_id"], Decimal(0)) + m["quantity"]
    if item_id in needed:
        raise ValidationFailed("materials", "El producto terminado no puede ser también un material.")
    active = set(db.scalars(select(InventoryItem.id).where(InventoryItem.client_id == client_id, InventoryItem.archived_at.is_(None),
                                                           InventoryItem.id.in_([item_id, *needed]))))
    if item_id not in active:
        raise ValidationFailed("item_id", "El producto no existe o está archivado.")
    if set(needed) - active:
        raise ValidationFailed("materials", "Uno de los materiales no existe o está archivado.")

    order = ProductionOrder(client_id=client_id, order_date=data["order_date"], lot=data.get("lot") or None, item_id=item_id, quantity=data["quantity"],
                            labor_cost=data["labor_cost"], overhead_cost=data["overhead_cost"], notes=data.get("notes") or None)
    db.add(order)
    db.flush()
    ledger = Ledger(db, client_id, [item_id, *needed])
    note = f"Producción {order.lot or ''}".strip()[:300]
    out = [ledger.move(i, kind="production_out", quantity=-q, when=order.order_date, production_id=order.id, notes=note) for i, q in needed.items()]
    order.materials_cost = -sum((m.total_cost for m in out), ZERO)
    total = order.materials_cost + order.labor_cost + order.overhead_cost
    ledger.move(item_id, kind="production_in", quantity=order.quantity, total=total, when=order.order_date, production_id=order.id, notes=note)
    ledger.close("materials")
    audit.record(db, action="create", entity_type="production_order", entity_id=str(order.id), admin_user_id=actor.admin_user_id,
                 client_id=client_id, after=audit.snapshot(order), ip_address=actor.ip_address)
    return order, warnings


def delete_production(db: Session, order: ProductionOrder, actor) -> None:
    old = list(db.scalars(select(InventoryMovement).where(InventoryMovement.client_id == order.client_id, InventoryMovement.production_id == order.id)))
    ledger = Ledger(db, order.client_id, [m.item_id for m in old])
    ledger.undo(old)
    db.execute(delete(InventoryMovement).where(InventoryMovement.client_id == order.client_id, InventoryMovement.production_id == order.id))
    ledger.close("production")
    audit.record(db, action="delete", entity_type="production_order", entity_id=str(order.id), admin_user_id=actor.admin_user_id,
                 client_id=order.client_id, before=audit.snapshot(order), ip_address=actor.ip_address)
    db.delete(order)
    db.flush()


# ---------------------------------------------------------------- efecto en los estados financieros
def result_effects(db: Session, client_id: uuid.UUID, date_from: date | None, date_to: date | None) -> dict:
    """Lo que el inventario cambia en el resultado del período. Sin artículos vinculados, todo es cero y las cifras
    son las de siempre (compras = costo del período)."""
    base = [InventoryMovement.client_id == client_id, *date_filters(InventoryMovement.movement_date, date_from, date_to)]

    def total(kind: str) -> Decimal:
        return scalar_sum(db, InventoryMovement.total_cost, InventoryMovement.kind == kind, *base)

    orders = [ProductionOrder.client_id == client_id, *date_filters(ProductionOrder.order_date, date_from, date_to)]
    absorbed = scalar_sum(db, ProductionOrder.labor_cost, *orders) + scalar_sum(db, ProductionOrder.overhead_cost, *orders)
    capitalized, cogs, waste = total("purchase"), -total("sale"), -total("waste")
    return {"capitalized": capitalized, "cogs": cogs, "waste": waste, "absorbed": absorbed,
            "net": capitalized + absorbed - cogs - waste}   # se suma a la utilidad
