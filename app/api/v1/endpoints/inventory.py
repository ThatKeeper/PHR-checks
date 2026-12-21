import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, actor_from, require_client
from app.api.helpers import Page, get_or_404, jsonify, record_service, reject_nulls
from app.core.database import get_db
from app.core.errors import ValidationFailed
from app.models import InventoryItem
from app.repositories import InventoryRepository
from app.schemas.modules import InventoryIn, InventoryOut, InventoryUpdate, StockAdjustIn
from app.services import audit, stock
from app.services.accounting.money import ZERO, q2

router = APIRouter(prefix="/inventory", tags=["inventory"])


def _ensure_unique_code(db: Session, client_id, code: str, exclude_id=None) -> None:
    stmt = InventoryRepository(db, client_id).query().where(func.lower(InventoryItem.code) == code.lower())
    if exclude_id:
        stmt = stmt.where(InventoryItem.id != exclude_id)
    if db.scalar(stmt.limit(1)):
        raise ValidationFailed("code", "Ya existe un artículo activo con este código.")


def repo_low(db: Session, client_id) -> int:
    return int(db.scalar(select(func.count()).select_from(InventoryItem).where(
        InventoryItem.client_id == client_id, InventoryItem.archived_at.is_(None), InventoryItem.min_stock > 0,
        InventoryItem.quantity <= InventoryItem.min_stock)) or 0)


@router.get("")
def list_inventory(
    q: str | None = None, archived: bool = False, category: str | None = Query(None, max_length=20), low: bool = False, page: Page = Depends(),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    repo = InventoryRepository(db, ctx.client_id)
    stmt = repo.query(include_archived=archived)
    stmt = stmt.where(InventoryItem.archived_at.is_not(None)) if archived else stmt
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(InventoryItem.code.ilike(like), InventoryItem.name.ilike(like)))
    if category:
        stmt = stmt.where(InventoryItem.category == category)
    if low:
        stmt = stmt.where(InventoryItem.min_stock > 0, InventoryItem.quantity <= InventoryItem.min_stock)
    items, total = repo.paginate(stmt, order_by=[InventoryItem.code], limit=page.limit, offset=page.offset)
    value = sum((q2(i.quantity * i.unit_cost) for i in db.scalars(stmt.order_by(None))), ZERO)
    return jsonify({
        "items": [InventoryOut.model_validate(i).model_dump(mode="json") for i in items],
        "total": total, "totals": {"count": total, "inventory_value": value, "low_stock": repo_low(db, ctx.client_id)},
    })


@router.post("", response_model=InventoryOut, status_code=201)
def create_item(payload: InventoryIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["code"] = data["code"] or stock.next_code(db, ctx.client_id, data["category"])
    _ensure_unique_code(db, ctx.client_id, data["code"])
    return record_service(db, ctx, request, InventoryRepository, "inventory_item").create(data, hook=lambda item: stock.record_opening(db, item))


@router.patch("/{item_id}", response_model=InventoryOut)
def update_item(item_id: uuid.UUID, payload: InventoryUpdate, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    changes = payload.model_dump(exclude_unset=True)
    reject_nulls(changes, set())
    if "code" in changes:
        if not changes["code"]:
            raise ValidationFailed("code", "Este campo es obligatorio.")
        _ensure_unique_code(db, ctx.client_id, changes["code"], exclude_id=item_id)
    before = get_or_404(InventoryRepository(db, ctx.client_id), item_id).quantity
    return record_service(db, ctx, request, InventoryRepository, "inventory_item").update(
        item_id, changes, hook=lambda item: stock.record_manual_change(db, item, before))


@router.get("/{item_id}/movements")
def item_kardex(item_id: uuid.UUID, page: Page = Depends(), ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """Kardex: entradas y salidas del artículo con su saldo."""
    item = get_or_404(InventoryRepository(db, ctx.client_id), item_id, include_archived=True)
    data = stock.kardex(db, item, page.limit, page.offset)
    return jsonify({**data, "item": InventoryOut.model_validate(item).model_dump(mode="json")})


@router.post("/{item_id}/movements", response_model=InventoryOut, status_code=201)
def adjust_item(item_id: uuid.UUID, payload: StockAdjustIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    """Ajuste por conteo físico o merma (vencimiento, rotura, rechazo de calidad)."""
    item = get_or_404(InventoryRepository(db, ctx.client_id), item_id)
    before = audit.snapshot(item)
    stock.adjust(db, item, kind=payload.kind, quantity=payload.quantity, when=payload.movement_date, notes=payload.notes)
    actor = actor_from(request, ctx.auth)
    audit.record(db, action="update", entity_type="inventory_item", entity_id=str(item.id), admin_user_id=actor.admin_user_id,
                 client_id=ctx.client_id, before=before, after={**audit.snapshot(item), "movement": payload.kind, "notes": payload.notes},
                 ip_address=actor.ip_address)
    db.commit()
    return item


@router.post("/{item_id}/archive", response_model=InventoryOut)
def archive_item(item_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    return record_service(db, ctx, request, InventoryRepository, "inventory_item").archive(item_id)


@router.post("/{item_id}/restore", response_model=InventoryOut)
def restore_item(item_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    item = get_or_404(InventoryRepository(db, ctx.client_id), item_id, include_archived=True)
    _ensure_unique_code(db, ctx.client_id, item.code, exclude_id=item.id)
    return record_service(db, ctx, request, InventoryRepository, "inventory_item").restore(item_id)


@router.delete("/{item_id}", status_code=204)
def delete_item(item_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    record_service(db, ctx, request, InventoryRepository, "inventory_item").delete(
        item_id, hook=lambda item: stock.before_delete_item(db, item))
    return Response(status_code=204)
