"""Pasivos y patrimonio comparten estructura (concepto, monto, fecha opcional, notas)."""
import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, require_client
from app.api.helpers import Page, get_or_404, jsonify, record_service, reject_nulls
from app.core.database import get_db
from app.models import EquityEntry, Liability
from app.repositories import EquityRepository, LiabilityRepository
from app.schemas.modules import ConceptIn, ConceptOut, ConceptUpdate
from app.services.accounting.money import D
from app.services.ledger.accounts import validate_account


def _build(prefix: str, tag: str, model, repo_cls, entity_type: str) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])

    @router.get("")
    def list_(q: str | None = None, page: Page = Depends(), ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
        repo = repo_cls(db, ctx.client_id)
        stmt = repo.query()
        if q and q.strip():
            stmt = stmt.where(model.concept.ilike(f"%{q.strip()}%"))
        items, total = repo.paginate(stmt, order_by=[model.effective_date.desc(), model.created_at.desc()], limit=page.limit, offset=page.offset)
        sub = stmt.order_by(None).subquery()
        amount = D(db.scalar(select(func.sum(sub.c.amount))))
        return jsonify({
            "items": [ConceptOut.model_validate(i).model_dump(mode="json") for i in items],
            "total": total, "totals": {"count": total, "amount": amount},
        })

    @router.post("", response_model=ConceptOut, status_code=201)
    def create(payload: ConceptIn, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
        data = payload.model_dump()
        data["account_code"] = validate_account(db, ctx.client_id, data["account_code"])
        return record_service(db, ctx, request, repo_cls, entity_type).create(data)

    @router.patch("/{item_id}", response_model=ConceptOut)
    def update(item_id: uuid.UUID, payload: ConceptUpdate, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
        changes = payload.model_dump(exclude_unset=True)
        reject_nulls(changes, {"effective_date", "notes", "account_code"})
        if "account_code" in changes and changes["account_code"] != get_or_404(repo_cls(db, ctx.client_id), item_id).account_code:
            changes["account_code"] = validate_account(db, ctx.client_id, changes["account_code"])
        return record_service(db, ctx, request, repo_cls, entity_type).update(item_id, changes)

    @router.delete("/{item_id}", status_code=204)
    def delete(item_id: uuid.UUID, request: Request, ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db)):
        record_service(db, ctx, request, repo_cls, entity_type).delete(item_id)
        return Response(status_code=204)

    return router


liabilities_router = _build("/liabilities", "liabilities", Liability, LiabilityRepository, "liability")
equity_router = _build("/equity", "equity", EquityEntry, EquityRepository, "equity_entry")
