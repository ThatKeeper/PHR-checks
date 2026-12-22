import uuid

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.gateway import request_base_url
from app.api.deps import AuthContext, actor_from, get_client_ip, require_auth
from app.core.database import get_db
from app.core.errors import NotFound
from app.core.permissions import PERMISSIONS, Access, access_of, may_approve
from app.core.security import csrf_token_for
from app.core.sessions import clear_session_cookie, set_session_cookie
from app.models.mixins import as_utc
from app.schemas.auth import (
    ChangePasswordRequest, ChangePasswordResponse, LoginRequest, LoginResponse, MeResponse, ProfileIn, RegisterRequest,
    RegistrationDecision, RegistrationToken, SessionOut, UserOut,
)
from app.services import auth as auth_service
from app.services import profile, registration
from app.services.documents.service import read_limited

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_out(db: Session, user, access: Access) -> UserOut:
    return UserOut(id=user.id, email=user.email, last_login_at=as_utc(user.last_login_at), full_name=user.full_name, role=user.role,
                   role_name=access.role_name, can_approve=may_approve(user, access), view_only=access.view_only,
                   permissions=[key for key, _, _ in PERMISSIONS if access.can(key)], avatar_version=profile.versions(db, [user.id]).get(user.id))


def _session_out(session, current_id: uuid.UUID) -> SessionOut:
    return SessionOut(
        id=session.id,
        device_label=session.device_label,
        ip_address=session.ip_address,
        created_at=as_utc(session.created_at),
        last_seen_at=as_utc(session.last_seen_at),
        is_current=session.id == current_id,
    )


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    session, token, user = auth_service.login(
        db,
        email=payload.email,
        password=payload.password,
        ip=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    set_session_cookie(response, token, request)
    return LoginResponse(user=_user_out(db, user, access_of(db, user)), csrf_token=csrf_token_for(session.id))


@router.get("/me", response_model=MeResponse)
def me(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return MeResponse(
        user=_user_out(db, auth.user, auth.access),
        csrf_token=csrf_token_for(auth.session.id),
        session=_session_out(auth.session, auth.session.id),
    )


@router.post("/logout", status_code=204)
def logout(request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    auth_service.revoke_session(
        db, user=auth.user, session_id=auth.session.id, ip=get_client_ip(request), scope="self"
    )
    response = Response(status_code=204)
    clear_session_cookie(response, request)
    return response


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    auth_service.revoke_all_sessions(db, user=auth.user, ip=get_client_ip(request))
    response = Response(status_code=204)
    clear_session_cookie(response, request)
    return response


@router.post("/change-password", response_model=ChangePasswordResponse)
def change_password(payload: ChangePasswordRequest, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    revoked = auth_service.change_password(
        db, user=auth.user, current_session_id=auth.session.id, current_password=payload.current_password,
        new_password=payload.new_password, ip=get_client_ip(request),
    )
    return ChangePasswordResponse(revoked_other_sessions=revoked)


# ------------------------------------------------------------------ perfil propio (cualquier rol)
@router.patch("/profile", response_model=UserOut)
def update_profile(payload: ProfileIn, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    """Nombre visible: el que aparece en la cabecera y en la lista de usuarios."""
    profile.set_name(db, auth.user, actor_from(request, auth), payload.full_name)
    return _user_out(db, auth.user, auth.access)


@router.put("/avatar", response_model=UserOut)
def put_avatar(request: Request, file: UploadFile = File(...), auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    profile.set_avatar(db, auth.user, actor_from(request, auth), read_limited(file.file, profile.MAX_BYTES))
    return _user_out(db, auth.user, auth.access)


@router.delete("/avatar", response_model=UserOut)
def delete_avatar(request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    profile.remove_avatar(db, auth.user, actor_from(request, auth))
    return _user_out(db, auth.user, auth.access)


@router.get("/sessions", response_model=list[SessionOut])
def list_sessions(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    rows = auth_service.list_active_sessions(db, auth.user.id)
    return [_session_out(r, auth.session.id) for r in rows]


@router.delete("/sessions/{session_id}", status_code=204)
def revoke_session(
    session_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
):
    scope = "self" if session_id == auth.session.id else "remote"
    ok = auth_service.revoke_session(
        db, user=auth.user, session_id=session_id, ip=get_client_ip(request), scope=scope
    )
    if not ok:
        raise NotFound("La sesión no existe o ya fue cerrada.")
    response = Response(status_code=204)
    if scope == "self":
        clear_session_cookie(response, request)
    return response


# ------------------------------------------------------------------ registro con aprobación (rutas públicas)
REGISTER_OK = "Solicitud enviada. Cuando se apruebe, recibirás un correo y podrás entrar con tu correo y contraseña."


@router.post("/register", status_code=202)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Pública: crea una solicitud pendiente. Misma respuesta exista o no el correo (no revela cuentas)."""
    registration.register(db, full_name=payload.full_name, email=payload.email, password=payload.password,
                          ip=get_client_ip(request), request_base=request_base_url(request))
    return {"message": REGISTER_OK}


@router.post("/registrations/lookup")
def registration_lookup(payload: RegistrationToken, db: Session = Depends(get_db)):
    """Pública, autorizada por el token del enlace del correo: datos de la solicitud para revisarla."""
    user = registration.lookup(db, payload.token)
    return {"full_name": user.full_name, "email": user.email, "requested_at": as_utc(user.created_at)}


@router.post("/registrations/decide")
def registration_decide(payload: RegistrationDecision, request: Request, db: Session = Depends(get_db)):
    """Pública, autorizada por el token (un solo uso): aprueba o rechaza desde el enlace del correo."""
    user = registration.decide_by_token(db, token=payload.token, approve=payload.approve, ip=get_client_ip(request),
                                        request_base=request_base_url(request))
    return {"status": user.status, "email": user.email, "full_name": user.full_name}
