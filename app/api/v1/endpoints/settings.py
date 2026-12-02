from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, actor_from, require_auth
from app.core.database import get_db
from app.schemas.modules import TaxSettings, TaxSettingsOut
from app.services import settings as svc
from app.services import system as system_svc

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("/tax", response_model=TaxSettingsOut)
def get_tax_settings(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return svc.get_tax_settings(db)


@router.put("/tax", response_model=TaxSettingsOut)
def put_tax_settings(payload: TaxSettings, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return svc.save_tax_settings(db, actor_from(request, auth), itbis_default_rate=payload.itbis_default_rate, isr_rate=payload.isr_rate)


@router.get("/document-rules")
def get_document_rules(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    from app.services.documents import service as documents

    return {"rules": documents.get_rules(db)}


@router.put("/document-rules")
def put_document_rules(payload: dict, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Reglas de clasificación por nombre/extensión: [{category, keywords[], extensions[]}]. Solo producen sugerencias."""
    from app.services.documents import service as documents

    return {"rules": documents.save_rules(db, actor_from(request, auth), payload.get("rules", []))}


@router.get("/system")
def get_system_status(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Estado de la base de datos, migraciones, almacenamiento y última copia de seguridad (solo lectura)."""
    return system_svc.system_status(db)
