"""Catálogo de cuentas, resumen por cuenta, producción y cuentas por cobrar y pagar."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import Field, model_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, actor_from, require_client
from app.api.helpers import Page, check_period, get_or_404, jsonify, record_service, reject_nulls
from app.core.database import get_db
from app.core.errors import Conflict
from app.models import InventoryItem, InventoryMovement, ProductionOrder
from app.repositories import AccountRepository, ProductionRepository
from app.schemas.common import In, NonNegMoney, PositiveMoney
from app.services import audit, stock
from app.services.accounting.money import ZERO, date_filters, scalar_sum
from app.services.ledger import accounts as svc
from app.services.ledger import receivables as credit

router = APIRouter(tags=["accounting"])
Group = Literal["asset", "liability", "equity", "income", "production", "cost", "expense"]
Nature = Literal["debit", "credit", "both"]
PositiveQuantity = Annotated[Decimal, Field(max_digits=14, decimal_places=3, gt=0)]


# ---------------------------------------------------------------- catálogo de cuentas
class AccountIn(In):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    group_key: Group
    nature: Nature
    usage: str | None = Field(None, max_length=1000)
    is_active: bool = True


class AccountUpdate(In):
    name: str | None = Field(None, min_length=1, max_length=200)
    group_key: Group | None = None
    nature: Nature | None = None
    usage: str | None = Field(None, max_length=1000)
    is_active: bool | None = None


def _account(a) -> dict:
    return {"id": a.id, "code": a.code, "name": a.name, "group_key": a.group_key, "group_label": svc.GROUPS[a.group_key], "nature": a.nature,
            "usage": a.usage, "is_active": a.is_active, "level": svc.level(a.code)}


@router.get("/accounts")
def list_accounts(q: str | None = None, page: Page = Depends(), ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    rows = svc.search(db, ctx.client_id, q)
    return {"items": [_account(a) for a in rows[page.offset:page.offset + page.limit]], "total": len(rows)}


@router.get("/accounts/summary")
def accounts_summary(date_from: date | None = None, date_to: date | None = None, ctx: ClientContext = Depends(require_client),
                     db: Session = Depends(get_db)):
    check_period(date_from, date_to)
    return jsonify(svc.account_summary(db, ctx.client_id, date_from, date_to or date.today()))


@router.post("/accounts", status_code=201)
def create_account(payload: AccountIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["code"] = svc.check_code(data["code"])
    svc.ensure_unique(db, ctx.client_id, data["code"])
    return _account(record_service(db, ctx, request, AccountRepository, "account").create(data))


@router.post("/accounts/template/food")
def load_template(request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """Carga el catálogo de manufactura de alimentos (solo añade las cuentas que falten)."""
    added = svc.load_food_template(db, ctx.client_id)
    actor = actor_from(request, ctx.auth)
    audit.record(db, action="import", entity_type="account", admin_user_id=actor.admin_user_id, client_id=ctx.client_id,
                 after={"template": "food", "added": added}, ip_address=actor.ip_address)
    db.commit()
    return {"added": added}


@router.patch("/accounts/{account_id}")
def update_account(account_id: uuid.UUID, payload: AccountUpdate, request: Request, ctx: ClientContext = Depends(require_client),
                   db: Session = Depends(get_db)):
    changes = payload.model_dump(exclude_unset=True)
    reject_nulls(changes, {"usage"})
    return _account(record_service(db, ctx, request, AccountRepository, "account").update(account_id, changes))


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    row = get_or_404(AccountRepository(db, ctx.client_id), account_id)
    if svc.in_use(db, ctx.client_id, row.code):
        raise Conflict("Esta cuenta tiene subcuentas o registros. Desactívala en lugar de eliminarla.", code="account_in_use")
    record_service(db, ctx, request, AccountRepository, "account").delete(account_id)
    return Response(status_code=204)


# ---------------------------------------------------------------- producción
class MaterialIn(In):
    item_id: uuid.UUID
    quantity: PositiveQuantity


class ProductionIn(In):
    order_date: date
    lot: str | None = Field(None, max_length=60)
    item_id: uuid.UUID | None = None
    item_name: str | None = Field(None, max_length=200)     # producto nuevo: se crea en el inventario
    quantity: PositiveQuantity
    materials: list[MaterialIn] = Field(min_length=1, max_length=100)
    labor_cost: NonNegMoney = Decimal("0.00")
    overhead_cost: NonNegMoney = Decimal("0.00")
    notes: str | None = Field(None, max_length=2000)

    @model_validator(mode="after")
    def _product(self):
        if not self.item_id and not self.item_name:
            raise ValueError("Indica el producto terminado.")
        return self


def _orders_out(db: Session, client_id: uuid.UUID, orders: list[ProductionOrder]) -> list[dict]:
    if not orders:
        return []
    moves = list(db.scalars(select(InventoryMovement).where(
        InventoryMovement.client_id == client_id, InventoryMovement.production_id.in_([o.id for o in orders]),
        InventoryMovement.kind == "production_out")))
    ids = {o.item_id for o in orders} | {m.item_id for m in moves}
    items = {i.id: i for i in db.scalars(select(InventoryItem).where(InventoryItem.client_id == client_id, InventoryItem.id.in_(ids)))}
    out = []
    for o in orders:
        total = o.materials_cost + o.labor_cost + o.overhead_cost
        out.append({
            "id": o.id, "order_date": o.order_date, "lot": o.lot, "item_id": o.item_id, "item_name": items[o.item_id].name,
            "unit": items[o.item_id].unit, "quantity": o.quantity, "materials_cost": o.materials_cost, "labor_cost": o.labor_cost,
            "overhead_cost": o.overhead_cost, "total_cost": total, "unit_cost": (total / o.quantity).quantize(Decimal("0.0001")), "notes": o.notes,
            "materials": [{"item_id": m.item_id, "name": items[m.item_id].name, "unit": items[m.item_id].unit, "quantity": -m.quantity,
                           "total_cost": -m.total_cost} for m in moves if m.production_id == o.id]})
    return out


@router.get("/production")
def list_production(date_from: date | None = None, date_to: date | None = None, q: str | None = None, page: Page = Depends(),
                    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    check_period(date_from, date_to)
    repo = ProductionRepository(db, ctx.client_id)
    where = date_filters(ProductionOrder.order_date, date_from, date_to)
    if q and q.strip():
        like = f"%{q.strip()}%"
        named = select(InventoryItem.id).where(InventoryItem.client_id == ctx.client_id, InventoryItem.name.ilike(like))
        where.append(or_(ProductionOrder.lot.ilike(like), ProductionOrder.item_id.in_(named)))
    rows, total = repo.paginate(repo.query().where(*where), order_by=[ProductionOrder.order_date.desc(), ProductionOrder.created_at.desc()],
                                limit=page.limit, offset=page.offset)
    costs = {name: scalar_sum(db, getattr(ProductionOrder, name), ProductionOrder.client_id == ctx.client_id, *where)
             for name in ("materials_cost", "labor_cost", "overhead_cost")}
    return jsonify({"items": _orders_out(db, ctx.client_id, rows), "total": total,
                    "totals": {"count": total, **costs, "total_cost": sum(costs.values(), ZERO)}})


@router.post("/production", status_code=201)
def create_production(payload: ProductionIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    order, warnings = stock.create_production(db, ctx.client_id, payload.model_dump(), actor_from(request, ctx.auth))
    db.commit()
    return jsonify({"item": _orders_out(db, ctx.client_id, [order])[0], "warnings": [{"code": "stock", "message": w} for w in warnings]})


@router.delete("/production/{order_id}", status_code=204)
def delete_production(order_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """Deshace el lote: devuelve los materiales y retira el producto terminado (si no se ha vendido)."""
    order = get_or_404(ProductionRepository(db, ctx.client_id), order_id)
    stock.delete_production(db, order, actor_from(request, ctx.auth))
    db.commit()
    return Response(status_code=204)


# ---------------------------------------------------------------- cuentas por cobrar y por pagar
class SettlementIn(In):
    settlement_date: date
    amount: PositiveMoney
    notes: str | None = Field(None, max_length=300)
    register_cash: bool = True      # además crea la entrada o salida en Flujo de caja


@router.get("/credit")
def list_credit(kind: Literal["receivable", "payable"], as_of: date | None = None, q: str | None = None, settled: bool = Query(False),
                page: Page = Depends(), ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    return jsonify(credit.listing(db, ctx.client_id, kind=kind, as_of=as_of or date.today(), q=q, settled=settled,
                                  limit=page.limit, offset=page.offset))


@router.get("/credit/{transaction_id}/settlements")
def list_settlements(transaction_id: uuid.UUID, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    rows = credit.settlements_of(db, ctx.client_id, transaction_id)
    return jsonify({"items": [{"id": s.id, "settlement_date": s.settlement_date, "amount": s.amount, "notes": s.notes,
                               "in_cash": s.cash_movement_id is not None} for s in rows]})


@router.post("/credit/{transaction_id}/settlements", status_code=201)
def add_settlement(transaction_id: uuid.UUID, payload: SettlementIn, request: Request, ctx: ClientContext = Depends(require_client),
                   db: Session = Depends(get_db)):
    row = credit.add_settlement(db, ctx.client_id, transaction_id, payload.model_dump(), actor_from(request, ctx.auth))
    return jsonify({"id": row.id, "amount": row.amount, "settlement_date": row.settlement_date})


@router.delete("/credit/{transaction_id}/settlements/{settlement_id}", status_code=204)
def delete_settlement(transaction_id: uuid.UUID, settlement_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client),
                      db: Session = Depends(get_db)):
    credit.delete_settlement(db, ctx.client_id, transaction_id, settlement_id, actor_from(request, ctx.auth))
    return Response(status_code=204)
