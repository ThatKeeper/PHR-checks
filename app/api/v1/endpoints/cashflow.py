import uuid
from datetime import date

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, require_client
from app.api.helpers import Page, check_period, jsonify, record_service, reject_nulls
from app.core.database import get_db
from app.repositories import CashMovementRepository
from app.schemas.modules import CashIn, CashOut, CashUpdate, Direction
from app.services.accounting import cashflow

router = APIRouter(prefix="/cash-movements", tags=["cashflow"])


@router.get("")
def list_movements(
    date_from: date | None = None, date_to: date | None = None, direction: Direction | None = None,
    category: str | None = None, q: str | None = None, page: Page = Depends(),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """`summary` depende solo del período; `items` también respeta categoría, dirección y búsqueda."""
    check_period(date_from, date_to)
    data = cashflow.list_movements(db, ctx.client_id, date_from=date_from, date_to=date_to, direction=direction,
                                   category=category, q=q, limit=page.limit, offset=page.offset)
    data["items"] = [CashOut.model_validate(i).model_dump(mode="json") for i in data["items"]]
    data["source"] = "recorded"
    return jsonify(data)


@router.post("", response_model=CashOut, status_code=201)
def create_movement(payload: CashIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    return record_service(db, ctx, request, CashMovementRepository, "cash_movement").create(payload.model_dump())


@router.patch("/{movement_id}", response_model=CashOut)
def update_movement(movement_id: uuid.UUID, payload: CashUpdate, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    changes = payload.model_dump(exclude_unset=True)
    reject_nulls(changes, set())
    return record_service(db, ctx, request, CashMovementRepository, "cash_movement").update(movement_id, changes)


@router.delete("/{movement_id}", status_code=204)
def delete_movement(movement_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    record_service(db, ctx, request, CashMovementRepository, "cash_movement").delete(movement_id)
    return Response(status_code=204)
