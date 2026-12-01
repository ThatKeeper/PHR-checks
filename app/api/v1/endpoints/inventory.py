import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, require_client
from app.api.helpers import Page, get_or_404, jsonify, record_service, reject_nulls
from app.core.database import get_db
from app.core.errors import ValidationFailed
from app.models import InventoryItem
from app.repositories import InventoryRepository
from app.schemas.modules import InventoryIn, InventoryOut, InventoryUpdate
from app.services.accounting.money import ZERO, q2

router = APIRouter(prefix="/inventory", tags=["inventory"])


def _ensure_unique_code(db: Session, client_id, code: str, exclude_id=None) -> None:
    stmt = InventoryRepository(db, client_id).query().where(func.lower(InventoryItem.code) == code.lower())
    if exclude_id:
        stmt = stmt.where(InventoryItem.id != exclude_id)
    if db.scalar(stmt.limit(1)):
        raise ValidationFailed("code", "Ya existe un artículo activo con este código.")


@router.get("")
def list_inventory(
    q: str | None = None, archived: bool = False, page: Page = Depends(),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    repo = InventoryRepository(db, ctx.client_id)
    stmt = repo.query(include_archived=archived)
    stmt = stmt.where(InventoryItem.archived_at.is_not(None)) if archived else stmt
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(InventoryItem.code.ilike(like), InventoryItem.name.ilike(like)))
    items, total = repo.paginate(stmt, order_by=[InventoryItem.code], limit=page.limit, offset=page.offset)
    value = sum((q2(i.quantity * i.unit_cost) for i in db.scalars(stmt.order_by(None))), ZERO)
    return jsonify({
        "items": [InventoryOut.model_validate(i).model_dump(mode="json") for i in items],
        "total": total, "totals": {"count": total, "inventory_value": value},
    })


@router.post("", response_model=InventoryOut, status_code=201)
def create_item(payload: InventoryIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    _ensure_unique_code(db, ctx.client_id, payload.code)
    return record_service(db, ctx, request, InventoryRepository, "inventory_item").create(payload.model_dump())


@router.patch("/{item_id}", response_model=InventoryOut)
def update_item(item_id: uuid.UUID, payload: InventoryUpdate, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    changes = payload.model_dump(exclude_unset=True)
    reject_nulls(changes, set())
    if "code" in changes:
        _ensure_unique_code(db, ctx.client_id, changes["code"], exclude_id=item_id)
    return record_service(db, ctx, request, InventoryRepository, "inventory_item").update(item_id, changes)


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
    record_service(db, ctx, request, InventoryRepository, "inventory_item").delete(item_id)
    return Response(status_code=204)
