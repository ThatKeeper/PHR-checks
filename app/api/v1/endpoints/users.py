"""Usuarios de la oficina y registro (solo el propietario). Son de la cuenta, no de un cliente contable."""
import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, get_client_ip, require_auth
from app.core.database import get_db
from app.models.mixins import as_utc
from app.schemas.auth import RegistrationSettingsIn
from app.services import registration

router = APIRouter(prefix="/users", tags=["users"])


def _out(u) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "status": u.status,
            "is_active": u.is_active, "created_at": as_utc(u.created_at), "last_login_at": as_utc(u.last_login_at)}


@router.get("")
def list_users(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    registration.require_owner(auth.user)
    return {"items": [_out(u) for u in registration.list_users(db)], "registration": registration.get_config(db)}


@router.put("/registration-settings")
def put_registration_settings(payload: RegistrationSettingsIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    registration.require_owner(auth.user)
    return registration.update_config(db, actor=auth.user, enabled=payload.enabled, approver_email=payload.approver_email,
                                      ip=get_client_ip(request))


@router.post("/{user_id}/approve")
def approve_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(registration.decide(db, actor=auth.user, user_id=user_id, approve=True, ip=get_client_ip(request), request_base=str(request.base_url)))


@router.post("/{user_id}/reject")
def reject_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(registration.decide(db, actor=auth.user, user_id=user_id, approve=False, ip=get_client_ip(request), request_base=str(request.base_url)))


@router.post("/{user_id}/deactivate")
def deactivate_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(registration.set_active(db, actor=auth.user, user_id=user_id, active=False, ip=get_client_ip(request)))


@router.post("/{user_id}/activate")
def activate_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(registration.set_active(db, actor=auth.user, user_id=user_id, active=True, ip=get_client_ip(request)))
