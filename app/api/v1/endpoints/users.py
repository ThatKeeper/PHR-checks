"""Usuarios de la oficina y registro. El propietario administra todo; los miembros con permiso de aprobar solo ven y
deciden las solicitudes pendientes. Son de la cuenta, no de un cliente contable."""
import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.gateway import request_base_url
from app.api.deps import AuthContext, get_client_ip, require_auth
from app.core.database import get_db
from app.models.mixins import as_utc
from app.schemas.auth import ApproveIn, ApproverIn, RegistrationSettingsIn, RoleIn
from app.services import registration

router = APIRouter(prefix="/users", tags=["users"])


def _out(u) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "status": u.status, "can_approve": u.may_approve,
            "is_active": u.is_active, "created_at": as_utc(u.created_at), "last_login_at": as_utc(u.last_login_at)}


@router.get("")
def list_users(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    registration.require_approver(auth.user)
    return {"items": [_out(u) for u in registration.list_users(db, auth.user)], "registration": registration.get_config(db),
            "can_manage": auth.user.is_admin, "viewer_role": auth.user.role}


@router.put("/{user_id}/role")
def set_role(user_id: uuid.UUID, payload: RoleIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Administrador, usuario o solo lectura. Nombrar o quitar administradores es solo del propietario."""
    return _out(registration.set_role(db, actor=auth.user, user_id=user_id, role=payload.role, ip=get_client_ip(request)))


@router.put("/{user_id}/approver")
def set_approver(user_id: uuid.UUID, payload: ApproverIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """El propietario elige qué miembros pueden aprobar o rechazar solicitudes de acceso."""
    return _out(registration.set_approver(db, actor=auth.user, user_id=user_id, can_approve=payload.can_approve, ip=get_client_ip(request)))


@router.put("/registration-settings")
def put_registration_settings(payload: RegistrationSettingsIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return registration.update_config(db, actor=auth.user, enabled=payload.enabled, approver_email=payload.approver_email,
                                      ip=get_client_ip(request))


@router.post("/{user_id}/approve")
def approve_user(user_id: uuid.UUID, request: Request, payload: ApproveIn | None = None,
                 auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    role = payload.role if payload else "member"
    return _out(registration.decide(db, actor=auth.user, user_id=user_id, approve=True, ip=get_client_ip(request),
                                    request_base=request_base_url(request), role=role))


@router.post("/{user_id}/reject")
def reject_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(registration.decide(db, actor=auth.user, user_id=user_id, approve=False, ip=get_client_ip(request), request_base=request_base_url(request)))


@router.post("/{user_id}/deactivate")
def deactivate_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(registration.set_active(db, actor=auth.user, user_id=user_id, active=False, ip=get_client_ip(request)))


@router.post("/{user_id}/activate")
def activate_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(registration.set_active(db, actor=auth.user, user_id=user_id, active=True, ip=get_client_ip(request)))
