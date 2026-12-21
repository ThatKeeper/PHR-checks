import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, require_client
from app.api.helpers import Page, get_or_404, jsonify, record_service, reject_nulls
from app.core.database import get_db
from app.core.errors import ValidationFailed
from app.models import FixedAsset
from app.repositories import FixedAssetRepository
from app.schemas.modules import AssetIn, AssetOut, AssetUpdate
from app.services.accounting.depreciation import depreciation
from app.services.accounting.money import ZERO
from app.services.ledger.accounts import validate_account

router = APIRouter(prefix="/assets", tags=["assets"])


def asset_out(asset: FixedAsset, as_of: date) -> dict:
    data = depreciation(cost=asset.cost, residual=asset.residual_value, useful_life_years=asset.useful_life_years,
                        start=asset.acquisition_date, as_of=as_of)
    base = {c.key: getattr(asset, c.key) for c in FixedAsset.__table__.columns}
    return AssetOut(**{**base, **data}).model_dump(mode="json")


@router.get("")
def list_assets(
    as_of: date | None = None, q: str | None = None, archived: bool = False, page: Page = Depends(),
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    cutoff = as_of or date.today()
    repo = FixedAssetRepository(db, ctx.client_id)
    stmt = repo.query(include_archived=archived)
    if archived:
        stmt = stmt.where(FixedAsset.archived_at.is_not(None))
    if q and q.strip():
        stmt = stmt.where(FixedAsset.name.ilike(f"%{q.strip()}%"))
    items, total = repo.paginate(stmt, order_by=[FixedAsset.acquisition_date.desc()], limit=page.limit, offset=page.offset)
    rows = [asset_out(a, cutoff) for a in items]
    all_rows = [asset_out(a, cutoff) for a in db.scalars(stmt.order_by(None))]
    totals = {
        "count": total,
        "cost": sum((Decimal(r["cost"]) for r in all_rows), ZERO),
        "accumulated_depreciation": sum((Decimal(r["accumulated_depreciation"]) for r in all_rows), ZERO),
        "book_value": sum((Decimal(r["book_value"]) for r in all_rows), ZERO),
    }
    return jsonify({"as_of": cutoff, "items": rows, "total": total, "totals": totals})


def _validate_residual(cost, residual) -> None:
    if residual > cost:
        raise ValidationFailed("residual_value", "El valor residual no puede superar el costo.")


@router.post("", status_code=201)
def create_asset(payload: AssetIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["account_code"] = validate_account(db, ctx.client_id, data["account_code"])
    asset = record_service(db, ctx, request, FixedAssetRepository, "fixed_asset").create(data)
    return asset_out(asset, date.today())


@router.patch("/{asset_id}")
def update_asset(asset_id: uuid.UUID, payload: AssetUpdate, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    current = get_or_404(FixedAssetRepository(db, ctx.client_id), asset_id)
    changes = payload.model_dump(exclude_unset=True)
    reject_nulls(changes, {"account_code"})
    if changes.get("account_code") != current.account_code and "account_code" in changes:
        changes["account_code"] = validate_account(db, ctx.client_id, changes["account_code"])
    _validate_residual(changes.get("cost", current.cost), changes.get("residual_value", current.residual_value))
    asset = record_service(db, ctx, request, FixedAssetRepository, "fixed_asset").update(asset_id, changes)
    return asset_out(asset, date.today())


@router.post("/{asset_id}/archive")
def archive_asset(asset_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    return asset_out(record_service(db, ctx, request, FixedAssetRepository, "fixed_asset").archive(asset_id), date.today())


@router.post("/{asset_id}/restore")
def restore_asset(asset_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    return asset_out(record_service(db, ctx, request, FixedAssetRepository, "fixed_asset").restore(asset_id), date.today())


@router.delete("/{asset_id}", status_code=204)
def delete_asset(asset_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
    record_service(db, ctx, request, FixedAssetRepository, "fixed_asset").delete(asset_id)
    return Response(status_code=204)
