"""Estados financieros e impuestos DGII (solo lectura / exportación)."""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import ClientContext, actor_from, require_client
from app.api.helpers import check_period, jsonify
from app.core.database import get_db
from app.services import audit
from app.services.accounting.statements import financial_statements
from app.services.exports import dgii
from app.services.exports.pdf import statements_pdf
from app.services.tax.summary import tax_summary

router = APIRouter(tags=["reports"])
Kind = Literal["606", "607"]


def _period(date_from: date | None, date_to: date | None) -> tuple[date | None, date]:
    check_period(date_from, date_to)
    return date_from, date_to or date.today()


@router.get("/financial-statements")
def get_financial_statements(
    date_from: date | None = None, date_to: date | None = None,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """Sin `date_to` se usa hoy; sin `date_from`, desde el inicio de los registros."""
    start, end = _period(date_from, date_to)
    return jsonify(financial_statements(db, ctx.client_id, start, end))


@router.get("/financial-statements/pdf")
def download_financial_statements_pdf(
    request: Request, date_from: date | None = None, date_to: date | None = None,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    """PDF de los estados financieros del cliente activo. No calcula nada: presenta el mismo resultado de
    `financial_statements()` que usa la pantalla, así el PDF y la interfaz no pueden discrepar."""
    start, end = _period(date_from, date_to)
    data = financial_statements(db, ctx.client_id, start, end)
    content = statements_pdf({"legal_name": ctx.client.legal_name, "rnc": ctx.client.rnc}, data)
    audit.record(
        db, action="export", entity_type="financial_statements_pdf", entity_id=str(ctx.client_id), admin_user_id=ctx.auth.user.id,
        client_id=ctx.client_id, after={"date_from": str(start) if start else None, "date_to": str(end), "bytes": len(content)},
        ip_address=actor_from(request, ctx.auth).ip_address,
    )
    db.commit()
    name = f"Estados_financieros_{ctx.client.rnc}_{start or 'inicio'}_{end}.pdf"
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/taxes/summary")
def get_tax_summary(
    date_from: date | None = None, date_to: date | None = None,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    start, end = _period(date_from, date_to)
    return jsonify(tax_summary(db, ctx.client_id, start, end))


@router.get("/taxes/{kind}/check")
def check_export(
    kind: Kind, date_from: date | None = None, date_to: date | None = None,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    start, end = _period(date_from, date_to)
    result = dgii.build_export(db, ctx.client_id, kind, start, end)
    result.pop("_transactions")
    return jsonify(result)


@router.get("/taxes/{kind}/download")
def download_export(
    kind: Kind, request: Request, date_from: date | None = None, date_to: date | None = None,
    ctx: ClientContext = Depends(require_client), db: Session = Depends(get_db),
):
    start, end = _period(date_from, date_to)
    result = dgii.build_export(db, ctx.client_id, kind, start, end)
    content = dgii.to_csv_bytes(result["_transactions"])
    audit.record(
        db, action="export", entity_type="tax_export", entity_id=kind, admin_user_id=ctx.auth.user.id,
        client_id=ctx.client_id, after={"rows": result["rows_included"], "omitted": result["rows_omitted"],
                                         "date_from": str(start) if start else None, "date_to": str(end)},
        ip_address=actor_from(request, ctx.auth).ip_address,
    )
    db.commit()
    name = f"{kind}_PRELIMINAR_{ctx.client.rnc}_{start or 'inicio'}_{end}.csv"
    return Response(content, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="{name}"', "X-Export-Status": "preliminary",
    })
