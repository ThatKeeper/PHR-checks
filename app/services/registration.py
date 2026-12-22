"""Registro de usuarios con aprobación del propietario.

Flujo: la persona pide acceso (/registro) → queda «pendiente» y NO puede entrar → se envía un correo al aprobador
(el propietario o el correo que él configure; también pueden decidir desde la app los miembros con permiso de aprobar) con un enlace de un solo uso → al aprobar, la cuenta se activa y la
persona recibe un aviso. Las solicitudes también se pueden aprobar o rechazar desde Configuración.

Seguridad:
- La respuesta al registrarse es siempre la misma (no revela si un correo ya existe).
- El enlace lleva un token aleatorio; en la base solo se guarda su hash. Caduca y se invalida al decidir.
- El enlace se construye con la dirección pública configurada, nunca con la cabecera Host de quien se registra.
- Límite de solicitudes por IP y hora.
"""
import html
import os
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Forbidden, NotFound, TooManyAttempts, ValidationFailed
from app.core.security import hash_password, hash_token, validate_email, validate_password_strength
from app.core.permissions import USERS_APPROVE, USERS_MANAGE, access_of, may_approve
from app.models.admin_user import (
    ROLE_MEMBER, ROLE_OWNER, ROLE_READONLY, STATUS_ACTIVE, STATUS_PENDING, STATUS_REJECTED, AdminUser,
)
from app.models.app_setting import AppSetting
from app.models.audit_log import AuditLog
from app.models.mixins import as_utc, utcnow
from app.models.session import UserSession
from app.services import audit, mailer, roles

SETTING_KEY = "registration"
MAX_REQUESTS_PER_IP_HOUR = 5


# ---------------------------------------------------------------- configuración (la cambia el propietario)
def _owner(db: Session) -> AdminUser | None:
    return db.scalar(select(AdminUser).where(AdminUser.role == ROLE_OWNER, AdminUser.status == STATUS_ACTIVE).order_by(AdminUser.created_at))


def get_config(db: Session) -> dict:
    s = get_settings()
    row = db.scalar(select(AppSetting).where(AppSetting.key == SETTING_KEY))
    stored = row.value if row else {}
    custom = (stored.get("approver_email") or s.registration_approver_email or "").strip() or None
    owner = _owner(db)
    return {
        "enabled": bool(stored.get("enabled", s.registration_enabled)),
        "approver_email": custom,
        "effective_approver_email": custom or (owner.email if owner else None),
        "mail_configured": s.mail_configured,
    }


def update_config(db: Session, *, actor: AdminUser, enabled: bool, approver_email: str | None, ip: str | None) -> dict:
    require_admin(db, actor)
    email = (approver_email or "").strip()
    if email:
        try:
            email = validate_email(email)
        except ValueError as exc:
            raise ValidationFailed("approver_email", str(exc)) from exc
    before = get_config(db)
    row = db.scalar(select(AppSetting).where(AppSetting.key == SETTING_KEY))
    value = {"enabled": bool(enabled), "approver_email": email or None}
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=SETTING_KEY, value=value))
    audit.record(db, action="update", entity_type="registration_settings", admin_user_id=actor.id,
                 before={"enabled": before["enabled"], "approver_email": before["approver_email"]}, after=value, ip_address=ip)
    db.commit()
    return get_config(db)


# ---------------------------------------------------------------- enlaces
def public_base_url(request_base: str | None = None) -> str:
    """Dirección para los enlaces de los correos. Orden: APP_PUBLIC_URL → dominio de producción de Vercel →
    la de la petición solo si está entre los orígenes permitidos → el primer origen permitido."""
    s = get_settings()
    if s.app_public_url:
        return s.app_public_url.rstrip("/")
    vercel_prod = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL")
    if vercel_prod:
        return f"https://{vercel_prod.strip('/')}"
    allowed = s.allowed_origins_list
    if request_base and request_base.rstrip("/") in allowed:
        return request_base.rstrip("/")
    return allowed[0] if allowed else "http://localhost:8080"


def _new_token(user: AdminUser) -> str:
    token = secrets.token_urlsafe(32)
    user.approval_token_hash = hash_token(token)
    user.approval_expires_at = utcnow() + timedelta(days=get_settings().registration_token_days)
    return token


def _user_by_token(db: Session, token: str) -> AdminUser:
    if not token or len(token) > 200:
        raise NotFound("El enlace no es válido.")
    user = db.scalar(select(AdminUser).where(AdminUser.approval_token_hash == hash_token(token)))
    if user is None or user.status != STATUS_PENDING:
        raise NotFound("El enlace no es válido o la solicitud ya fue atendida.")
    if user.approval_expires_at and as_utc(user.approval_expires_at) < utcnow():
        raise NotFound("El enlace caducó. Aprueba o rechaza la solicitud desde Configuración → Usuarios.")
    return user


# ---------------------------------------------------------------- correos
def _wrap_html(body: str) -> str:
    return ('<div style="font-family:Segoe UI,Arial,sans-serif;font-size:15px;line-height:1.5;color:#18221D;max-width:520px">'
            f'<p style="font-family:Georgia,serif;font-size:20px;margin:0 0 16px">PHR Consultas</p>{body}'
            '<p style="color:#5E6C64;font-size:12px;margin-top:24px">Este correo lo envía tu servidor de PHR Consultas.</p></div>')


def _button(href: str, label: str) -> str:
    return (f'<p><a href="{html.escape(href)}" style="display:inline-block;background:#1F3D8C;color:#fff;padding:10px 18px;'
            f'border-radius:6px;text-decoration:none;font-weight:600">{html.escape(label)}</a></p>')


def _notify_approver(db: Session, user: AdminUser, token: str, base: str) -> bool:
    to = get_config(db)["effective_approver_email"]
    if not to:
        return False
    link = f"{base}/aprobar?t={token}"
    who = f"{user.full_name} <{user.email}>" if user.full_name else user.email
    text = (f"{who} pidió acceso a PHR Consultas.\n\nSi la conoces y debe trabajar con los clientes de la oficina, ábrela aquí "
            f"para aprobarla o rechazarla:\n{link}\n\nEl enlace caduca en {get_settings().registration_token_days} días. "
            "También puedes decidir desde Configuración → Usuarios.\nSi no reconoces esta solicitud, recházala.")
    body = (f"<p><strong>{html.escape(user.full_name or user.email)}</strong> ({html.escape(user.email)}) pidió acceso a PHR Consultas.</p>"
            "<p>Si la conoces y debe trabajar con los clientes de la oficina, revisa la solicitud:</p>"
            f"{_button(link, 'Revisar la solicitud')}"
            f"<p style='color:#46544C;font-size:13px'>El enlace caduca en {get_settings().registration_token_days} días. "
            "También puedes decidir desde Configuración → Usuarios. Si no reconoces esta solicitud, recházala.</p>")
    return mailer.send(to, f"Solicitud de acceso: {user.full_name or user.email}", text, _wrap_html(body))


def _notify_applicant(user: AdminUser, approved: bool, base: str) -> bool:
    if approved:
        text = f"Tu cuenta de PHR Consultas fue aprobada. Ya puedes entrar:\n{base}/login"
        body = "<p>Tu cuenta de PHR Consultas fue aprobada. Ya puedes entrar con tu correo y tu contraseña.</p>" + _button(f"{base}/login", "Entrar")
        return mailer.send(user.email, "Tu cuenta de PHR Consultas fue aprobada", text, _wrap_html(body))
    text = "Tu solicitud de acceso a PHR Consultas no fue aprobada. Si crees que es un error, habla con el responsable de la oficina."
    return mailer.send(user.email, "Tu solicitud de acceso a PHR Consultas", text, _wrap_html(f"<p>{html.escape(text)}</p>"))


# ---------------------------------------------------------------- registro
def register(db: Session, *, full_name: str, email: str, password: str, ip: str | None, request_base: str | None) -> None:
    """Crea la solicitud. Devuelve siempre igual (aunque el correo exista) para no revelar qué cuentas hay."""
    if not get_config(db)["enabled"]:
        raise Forbidden("El registro de cuentas nuevas está desactivado. Pide acceso al responsable de la oficina.")
    name = " ".join((full_name or "").split())
    if not 2 <= len(name) <= 150:
        raise ValidationFailed("full_name", "Escribe tu nombre (entre 2 y 150 caracteres).")
    try:
        email_n = validate_email(email)
    except ValueError as exc:
        raise ValidationFailed("email", str(exc)) from exc
    try:
        validate_password_strength(password)
    except ValueError as exc:
        raise ValidationFailed("password", str(exc)) from exc

    if ip:
        recent = db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.entity_type == "registration", AuditLog.ip_address == ip, AuditLog.created_at >= utcnow() - timedelta(hours=1)))
        if recent >= MAX_REQUESTS_PER_IP_HOUR:
            raise TooManyAttempts(3600)

    existing = db.scalar(select(AdminUser).where(AdminUser.email == email_n))
    if existing is not None:
        audit.record(db, action="create", entity_type="registration", after={"duplicate": True}, ip_address=ip)
        db.commit()
        return

    user = AdminUser(email=email_n, full_name=name, password_hash=hash_password(password),
                     role=ROLE_MEMBER, status=STATUS_PENDING, is_active=False)
    token = _new_token(user)
    db.add(user)
    db.flush()
    audit.record(db, action="create", entity_type="registration", entity_id=str(user.id), admin_user_id=None,
                 after={"email": email_n, "full_name": name}, ip_address=ip)
    db.commit()
    _notify_approver(db, user, token, public_base_url(request_base))


def lookup(db: Session, token: str) -> AdminUser:
    return _user_by_token(db, token)


def _apply_decision(db: Session, user: AdminUser, *, approve: bool, actor_id: uuid.UUID | None, ip: str | None, via: str) -> None:
    user.status = STATUS_ACTIVE if approve else STATUS_REJECTED
    user.is_active = approve
    user.approval_token_hash = None
    user.approval_expires_at = None
    user.decided_at = utcnow()
    user.decided_by_id = actor_id
    audit.record(db, action="update", entity_type="registration", entity_id=str(user.id), admin_user_id=actor_id,
                 after={"decision": "approved" if approve else "rejected", "via": via, "email": user.email}, ip_address=ip)
    db.commit()


def decide_by_token(db: Session, *, token: str, approve: bool, ip: str | None, request_base: str | None) -> AdminUser:
    user = _user_by_token(db, token)
    _apply_decision(db, user, approve=approve, actor_id=None, ip=ip, via="email")
    _notify_applicant(user, approve, public_base_url(request_base))
    return user


# ---------------------------------------------------------------- administración
def require_owner(user: AdminUser) -> None:
    if not user.is_owner:
        raise Forbidden("Solo el desarrollador de la cuenta puede hacer esto.")


def require_admin(db: Session, user: AdminUser) -> None:
    if not access_of(db, user).can(USERS_MANAGE):
        raise Forbidden("Tu rol no permite gestionar usuarios.")


def require_approver(db: Session, user: AdminUser) -> None:
    """Aprobar o rechazar solicitudes: por su rol, o porque se le dio ese permiso a esa persona."""
    if not may_approve(user, access_of(db, user)):
        raise Forbidden("No tienes permiso para aprobar solicitudes de acceso. Pídeselo al desarrollador.")


def _manageable(db: Session, actor: AdminUser, user: AdminUser | None, *, action: str) -> AdminUser:
    """Reglas comunes: nadie se gestiona a sí mismo ni al desarrollador; a quien gestiona usuarios (o tiene más acceso
    que uno), solo lo gestiona el desarrollador."""
    if user is None:
        raise NotFound("El usuario no existe.")
    if user.id == actor.id:
        raise Forbidden(f"No puedes {action} tu propia cuenta.")
    if user.is_owner:
        raise Forbidden(f"No se puede {action} la cuenta del desarrollador.")
    if not actor.is_owner:
        theirs = access_of(db, user)
        if theirs.can(USERS_MANAGE) or not access_of(db, actor).covers(theirs):
            raise Forbidden(f"Solo el desarrollador puede {action} esta persona.")
    return user


def can_manage(db: Session, actor: AdminUser, user: AdminUser) -> bool:
    """Para la interfaz: ¿se le ofrecen a `actor` los controles sobre `user`?"""
    if not access_of(db, actor).can(USERS_MANAGE):
        return False
    try:
        _manageable(db, actor, user, action="gestionar")
    except Forbidden:
        return False
    return True


def _assign(db: Session, actor: AdminUser, user: AdminUser, key: str) -> None:
    """Pone el rol. Nadie salvo el desarrollador da un rol que gestione usuarios ni que supere al suyo."""
    code, custom_id, access = roles.resolve(db, key)
    if not actor.is_owner and (access.can(USERS_MANAGE) or not access_of(db, actor).covers(access)):
        raise Forbidden("Solo el desarrollador puede asignar ese rol: tiene más permisos que el tuyo.")
    user.role, user.custom_role_id = code, custom_id


def set_role(db: Session, *, actor: AdminUser, user_id: uuid.UUID, role: str, ip: str | None) -> AdminUser:
    """Cambia el rol (`role`: «admin», «member», «readonly» o el id de uno personalizado).
    El cambio vale desde la siguiente petición de esa persona (el rol se lee de la base en cada una)."""
    require_admin(db, actor)
    user = _manageable(db, actor, db.get(AdminUser, user_id), action="cambiar el rol de")
    if user.status != STATUS_ACTIVE:
        raise ValidationFailed("role", "Primero aprueba la solicitud.")
    before = {"role": roles.key_of(user), "can_approve": bool(user.can_approve)}
    _assign(db, actor, user, role)
    if user.role != ROLE_MEMBER:
        user.can_approve = False   # en los demás roles lo decide el propio rol
    audit.record(db, action="update", entity_type="admin_user", entity_id=str(user.id), admin_user_id=actor.id,
                 before=before, after={"role": role, "email": user.email}, ip_address=ip)
    db.commit()
    return user


def set_approver(db: Session, *, actor: AdminUser, user_id: uuid.UUID, can_approve: bool, ip: str | None) -> AdminUser:
    """Quien gestiona usuarios decide qué personas pueden además aprobar solicitudes de acceso."""
    require_admin(db, actor)
    user = db.get(AdminUser, user_id)
    if user is None or user.status != STATUS_ACTIVE:
        raise NotFound("El usuario no existe o no está activo.")
    if access_of(db, user).can(USERS_APPROVE):
        raise Forbidden("Esta persona ya puede aprobar por su rol.")
    if user.role == ROLE_READONLY:
        raise Forbidden("Una cuenta de solo lectura no puede aprobar solicitudes.")
    before = bool(user.can_approve)
    user.can_approve = bool(can_approve)
    audit.record(db, action="update", entity_type="admin_user", entity_id=str(user.id), admin_user_id=actor.id,
                 before={"can_approve": before}, after={"can_approve": user.can_approve, "email": user.email}, ip_address=ip)
    db.commit()
    return user


def make_sole_owner(db: Session, *, email: str) -> list[str]:
    """Deja `email` como ÚNICO propietario; los demás propietarios pasan a ser usuarios normales (conservan su acceso
    y sus datos). Se usa al cambiar la cuenta principal (p. ej. a phrconsultas@gmail.com). Devuelve los degradados."""
    email_n = validate_email(email)
    target = db.scalar(select(AdminUser).where(AdminUser.email == email_n))
    if target is None or not target.is_owner or not target.is_active:
        raise ValueError("Esa cuenta no existe o no es propietaria activa.")
    demoted = []
    for other in db.scalars(select(AdminUser).where(AdminUser.role == ROLE_OWNER, AdminUser.id != target.id)):
        other.role = ROLE_MEMBER
        other.can_approve = False
        demoted.append(other.email)
        audit.record(db, action="update", entity_type="admin_user", entity_id=str(other.id), admin_user_id=target.id,
                     before={"role": ROLE_OWNER}, after={"role": ROLE_MEMBER, "via": "sole_owner"})
    db.commit()
    return demoted


def list_users(db: Session, viewer: AdminUser | None = None) -> list[AdminUser]:
    """Quien gestiona usuarios ve a todos; quien solo aprueba ve las solicitudes pendientes."""
    order = {STATUS_PENDING: 0, STATUS_ACTIVE: 1, STATUS_REJECTED: 2}
    users = list(db.scalars(select(AdminUser).order_by(AdminUser.created_at)))
    if viewer is not None and not access_of(db, viewer).can(USERS_MANAGE):
        users = [u for u in users if u.status == STATUS_PENDING]
    return sorted(users, key=lambda u: (order.get(u.status, 3), u.created_at))


def decide(db: Session, *, actor: AdminUser, user_id: uuid.UUID, approve: bool, ip: str | None, request_base: str | None,
           role: str = ROLE_MEMBER) -> AdminUser:
    """Al aprobar se elige el rol (usuario normal por defecto), que no puede superar al de quien aprueba."""
    require_approver(db, actor)
    user = db.get(AdminUser, user_id)
    if user is None or user.status != STATUS_PENDING:
        raise NotFound("La solicitud no existe o ya fue atendida.")
    if approve:
        _assign(db, actor, user, role)
    _apply_decision(db, user, approve=approve, actor_id=actor.id, ip=ip, via="app")
    _notify_applicant(user, approve, public_base_url(request_base))
    return user


def set_active(db: Session, *, actor: AdminUser, user_id: uuid.UUID, active: bool, ip: str | None) -> AdminUser:
    require_admin(db, actor)
    user = _manageable(db, actor, db.get(AdminUser, user_id), action="desactivar" if not active else "activar")
    if user.status == STATUS_PENDING:
        raise NotFound("El usuario no existe.")
    user.is_active = active
    user.status = STATUS_ACTIVE if active else user.status
    if not active:   # se cierran sus sesiones abiertas en el acto
        for s in db.scalars(select(UserSession).where(UserSession.admin_user_id == user.id, UserSession.revoked_at.is_(None))):
            s.revoked_at = utcnow()
    audit.record(db, action="update", entity_type="admin_user", entity_id=str(user.id), admin_user_id=actor.id,
                 after={"is_active": active, "email": user.email}, ip_address=ip)
    db.commit()
    return user
