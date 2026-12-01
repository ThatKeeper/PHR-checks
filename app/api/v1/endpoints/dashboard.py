from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, require_client
from app.api.helpers import check_period, jsonify
from app.core.database import get_db
from app.services.dashboard.dashboard import build_dashboard

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("")
def get_dashboard(
    date_from: date | None = None, date_to: date | None = None,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """Todo se calcula para UN cliente y un período. Sin `date_to` se usa hoy; sin `date_from`, desde el primer registro."""
    check_period(date_from, date_to)
    return jsonify(build_dashboard(db, ctx.client_id, date_from, date_to))
