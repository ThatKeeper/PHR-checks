"""Usuarios de la oficina y registro. Quien tiene el permiso «Gestionar usuarios» los administra; las personas con permiso de aprobar solo ven y
deciden las solicitudes pendientes. Son de la cuenta, no de un cliente contable."""
import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.core.gateway import request_base_url
from app.api.deps import AuthContext, actor_from, get_client_ip, require_auth
from app.core.database import get_db
from app.core.permissions import USERS_APPROVE, USERS_MANAGE, access_of, may_approve
from app.models.mixins import as_utc
from app.schemas.auth import ApproveIn, ApproverIn, ClientAccessIn, RegistrationSettingsIn, RoleIn
from app.services import profile, registration, roles

router = APIRouter(prefix="/users", tags=["users"])


def _views(db: Session, auth: AuthContext, users) -> list[dict]:
    names, photos = roles.names(db), profile.versions(db)
    out = []
    for u in users:
        access = access_of(db, u)
        out.append({
            "id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "role_key": roles.key_of(u),
            "role_name": names.get(roles.key_of(u), access.role_name), "status": u.status, "can_approve": may_approve(u, access),
            "approves_by_role": access.can(USERS_APPROVE), "is_active": u.is_active, "created_at": as_utc(u.created_at), "last_login_at": as_utc(u.last_login_at),
            "avatar_version": photos.get(u.id), "manageable": registration.can_manage(db, auth.user, u),
        })
    return out


def _out(db: Session, auth: AuthContext, user) -> dict:
    return _views(db, auth, [user])[0]


@router.get("")
def list_users(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    registration.require_approver(db, auth.user)
    return {"items": _views(db, auth, registration.list_users(db, auth.user)), "registration": registration.get_config(db),
            "can_manage": auth.access.can(USERS_MANAGE), "viewer_role": auth.user.role}


@router.get("/{user_id}/avatar")
def user_avatar(user_id: uuid.UUID, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Foto de perfil. La propia siempre; la de los demás, quien ve la lista de usuarios."""
    if user_id != auth.user.id:
        registration.require_approver(db, auth.user)
    return Response(profile.get_avatar(db, user_id), media_type="image/jpeg")


@router.get("/{user_id}/clients")
def user_clients(user_id: uuid.UUID, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return roles.user_clients(db, auth.access, user_id)


@router.put("/{user_id}/clients")
def put_user_clients(user_id: uuid.UUID, payload: ClientAccessIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Qué clientes ve o modifica ESTA persona, por encima de lo que diga su rol. Solo el desarrollador."""
    return roles.save_user_clients(db, auth.access, actor_from(request, auth), user_id, payload.clients)


@router.put("/{user_id}/role")
def set_role(user_id: uuid.UUID, payload: RoleIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Rol predeterminado o personalizado. Nadie da un rol que supere al suyo; co-propietarios, solo el desarrollador."""
    return _out(db, auth, registration.set_role(db, actor=auth.user, user_id=user_id, role=payload.role, ip=get_client_ip(request)))


@router.put("/{user_id}/approver")
def set_approver(user_id: uuid.UUID, payload: ApproverIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """El propietario elige qué miembros pueden aprobar o rechazar solicitudes de acceso."""
    return _out(db, auth, registration.set_approver(db, actor=auth.user, user_id=user_id, can_approve=payload.can_approve, ip=get_client_ip(request)))


@router.put("/registration-settings")
def put_registration_settings(payload: RegistrationSettingsIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return registration.update_config(db, actor=auth.user, enabled=payload.enabled, approver_email=payload.approver_email,
                                      ip=get_client_ip(request))


@router.post("/{user_id}/approve")
def approve_user(user_id: uuid.UUID, request: Request, payload: ApproveIn | None = None,
                 auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    role = payload.role if payload else "member"
    return _out(db, auth, registration.decide(db, actor=auth.user, user_id=user_id, approve=True, ip=get_client_ip(request),
                                    request_base=request_base_url(request), role=role))


@router.post("/{user_id}/reject")
def reject_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(db, auth, registration.decide(db, actor=auth.user, user_id=user_id, approve=False, ip=get_client_ip(request), request_base=request_base_url(request)))


@router.post("/{user_id}/deactivate")
def deactivate_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(db, auth, registration.set_active(db, actor=auth.user, user_id=user_id, active=False, ip=get_client_ip(request)))


@router.post("/{user_id}/activate")
def activate_user(user_id: uuid.UUID, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return _out(db, auth, registration.set_active(db, actor=auth.user, user_id=user_id, active=True, ip=get_client_ip(request)))
