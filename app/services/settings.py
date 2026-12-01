"""Ajustes fiscales configurables. La tasa de ISR NO tiene valor por defecto: depende del régimen y
debe definirla el administrador (los regímenes son texto libre y no se asume ninguna tasa)."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AppSetting
from app.services import audit
from app.services.records import Actor

TAX_KEY = "tax"
DEFAULTS = {"itbis_default_rate": "18.00", "isr_rate": None}


def get_tax_settings(db: Session) -> dict:
    row = db.scalar(select(AppSetting).where(AppSetting.key == TAX_KEY))
    data = {**DEFAULTS, **(row.value if row else {})}
    return {
        "itbis_default_rate": Decimal(str(data["itbis_default_rate"])),
        "isr_rate": Decimal(str(data["isr_rate"])) if data["isr_rate"] is not None else None,
    }


def save_tax_settings(db: Session, actor: Actor, *, itbis_default_rate: Decimal, isr_rate: Decimal | None) -> dict:
    before = get_tax_settings(db)
    value = {"itbis_default_rate": str(itbis_default_rate), "isr_rate": str(isr_rate) if isr_rate is not None else None}
    row = db.scalar(select(AppSetting).where(AppSetting.key == TAX_KEY))
    try:
        if row:
            row.value = value
        else:
            db.add(AppSetting(key=TAX_KEY, value=value))
        audit.record(
            db, action="update", entity_type="app_setting", entity_id=TAX_KEY, admin_user_id=actor.admin_user_id,
            before={k: str(v) if v is not None else None for k, v in before.items()}, after=value, ip_address=actor.ip_address,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return get_tax_settings(db)
