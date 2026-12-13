"""Autenticación: login con límite de intentos, sesiones por dispositivo y administración."""
import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Forbidden, InvalidCredentials, TooManyAttempts, ValidationFailed
from app.core.security import (
    DUMMY_HASH,
    generate_session_token,
    hash_password,
    hash_token,
    needs_rehash,
    validate_email,
    validate_password_strength,
    verify_password,
)
from app.core.sessions import device_label_from_ua
from app.models.admin_user import ROLE_OWNER, STATUS_ACTIVE, STATUS_PENDING, AdminUser
from app.models.login_attempt import LoginAttempt
from app.models.mixins import as_utc, utcnow
from app.models.session import UserSession
from app.services import audit

TOUCH_INTERVAL = timedelta(seconds=60)


# ---------------------------------------------------------------- límite de intentos
def _lock_retry_after(db: Session, email: str, ip: str | None) -> int | None:
    """Segundos hasta poder reintentar, o None si no hay bloqueo."""
    s = get_settings()
    now = utcnow()
    window = timedelta(minutes=s.login_lockout_minutes)
    filters = [LoginAttempt.email == email]
    if ip:
        filters.append(LoginAttempt.ip_address == ip)

    worst: int | None = None
    for flt in filters:
        rows = db.scalars(
            select(LoginAttempt.attempted_at)
            .where(flt, LoginAttempt.attempted_at >= now - window)
            .order_by(LoginAttempt.attempted_at.desc())
            .limit(s.login_max_failures)
        ).all()
        if len(rows) >= s.login_max_failures:
            # Se desbloquea cuando caduca el intento que ocupa la posición "máximo" más reciente.
            unlock_at = as_utc(rows[-1]) + window
            retry = max(1, int((unlock_at - now).total_seconds()))
            worst = max(worst or 0, retry)
    return worst


# ---------------------------------------------------------------- login / sesiones
def login(
    db: Session, *, email: str, password: str, ip: str | None, user_agent: str | None
) -> tuple[UserSession, str, AdminUser]:
    s = get_settings()
    now = utcnow()
    email_n = email.strip().lower()

    retry = _lock_retry_after(db, email_n, ip)
    if retry:
        audit.record(
            db, action="login", entity_type="admin_user", after={"success": False, "reason": "locked"}, ip_address=ip
        )
        db.commit()
        raise TooManyAttempts(retry)

    user = db.scalar(select(AdminUser).where(AdminUser.email == email_n))
    password_ok = verify_password(user.password_hash if user else DUMMY_HASH, password)

    if user and password_ok and not user.is_active and user.status != STATUS_ACTIVE:
        # Contraseña correcta pero la cuenta aún no se aprobó (o se rechazó): se explica, sin contar como intento fallido.
        audit.record(db, action="login", entity_type="admin_user", entity_id=str(user.id), admin_user_id=user.id,
                     after={"success": False, "reason": user.status}, ip_address=ip)
        db.commit()
        if user.status == STATUS_PENDING:
            raise Forbidden("Tu cuenta está pendiente de aprobación. Te avisaremos por correo cuando esté lista.", code="account_pending")
        raise Forbidden("Tu solicitud de acceso no fue aprobada. Habla con el responsable de la oficina.", code="account_rejected")

    if not (user and password_ok and user.is_active):
        db.add(LoginAttempt(email=email_n[:320], ip_address=ip, attempted_at=now))
        db.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at < now - timedelta(days=1)))
        audit.record(
            db,
            action="login",
            entity_type="admin_user",
            entity_id=str(user.id) if user else None,
            admin_user_id=user.id if user else None,
            after={"success": False},
            ip_address=ip,
        )
        db.commit()
        raise InvalidCredentials()

    db.execute(delete(LoginAttempt).where(LoginAttempt.email == email_n))
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    token = generate_session_token()
    session = UserSession(
        id=uuid.uuid4(),
        admin_user_id=user.id,
        session_token_hash=hash_token(token),
        device_label=device_label_from_ua(user_agent),
        user_agent=(user_agent or "")[:512] or None,
        ip_address=ip,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=s.session_max_days),
    )
    db.add(session)
    user.last_login_at = now
    audit.record(
        db,
        action="login",
        entity_type="session",
        entity_id=str(session.id),
        admin_user_id=user.id,
        after={"success": True, "device": session.device_label},
        ip_address=ip,
    )
    db.commit()
    return session, token, user


def resolve_session(db: Session, token: str | None) -> tuple[UserSession, AdminUser] | None:
    """Valida el token: no revocada, no caducada y sin exceder la inactividad permitida."""
    if not token:
        return None
    s = get_settings()
    session = db.scalar(select(UserSession).where(UserSession.session_token_hash == hash_token(token)))
    if session is None or session.revoked_at is not None:
        return None
    now = utcnow()
    last_seen = as_utc(session.last_seen_at)
    if as_utc(session.expires_at) <= now or now - last_seen > timedelta(minutes=s.session_idle_minutes):
        return None
    user = db.get(AdminUser, session.admin_user_id)
    if user is None or not user.is_active:
        return None
    if now - last_seen > TOUCH_INTERVAL:
        session.last_seen_at = now
        db.commit()
    return session, user


def list_active_sessions(db: Session, user_id: uuid.UUID) -> list[UserSession]:
    s = get_settings()
    now = utcnow()
    rows = db.scalars(
        select(UserSession)
        .where(
            UserSession.admin_user_id == user_id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            UserSession.last_seen_at > now - timedelta(minutes=s.session_idle_minutes),
        )
        .order_by(UserSession.last_seen_at.desc())
    ).all()
    return list(rows)


def revoke_session(
    db: Session, *, user: AdminUser, session_id: uuid.UUID, ip: str | None, scope: str = "remote"
) -> bool:
    """Revoca una sesión propia. Devuelve False si no existe o no pertenece al usuario."""
    session = db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.admin_user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
    )
    if session is None:
        return False
    session.revoked_at = utcnow()
    audit.record(
        db,
        action="logout",
        entity_type="session",
        entity_id=str(session.id),
        admin_user_id=user.id,
        after={"scope": scope},
        ip_address=ip,
    )
    db.commit()
    return True


def revoke_all_sessions(db: Session, *, user: AdminUser, ip: str | None) -> int:
    now = utcnow()
    rows = db.scalars(
        select(UserSession).where(UserSession.admin_user_id == user.id, UserSession.revoked_at.is_(None))
    ).all()
    for row in rows:
        row.revoked_at = now
    audit.record(
        db,
        action="logout",
        entity_type="session",
        admin_user_id=user.id,
        after={"scope": "all", "count": len(rows)},
        ip_address=ip,
    )
    db.commit()
    return len(rows)


def change_password(
    db: Session, *, user: AdminUser, current_session_id: uuid.UUID, current_password: str, new_password: str, ip: str | None
) -> int:
    """Cambio de contraseña desde Configuración. Exige la contraseña actual (una sesión robada no basta), comparte
    el bloqueo por intentos fallidos con el login y cierra TODAS las demás sesiones. Devuelve cuántas cerró."""
    retry = _lock_retry_after(db, user.email, ip)
    if retry:
        raise TooManyAttempts(retry)
    now = utcnow()
    if not verify_password(user.password_hash, current_password):
        db.add(LoginAttempt(email=user.email[:320], ip_address=ip, attempted_at=now))
        audit.record(db, action="update", entity_type="admin_user", entity_id=str(user.id), admin_user_id=user.id,
                     after={"password_changed": False, "reason": "wrong_current_password"}, ip_address=ip)
        db.commit()
        raise ValidationFailed("current_password", "La contraseña actual no es correcta.")
    try:
        validate_password_strength(new_password)
    except ValueError as exc:
        raise ValidationFailed("new_password", str(exc)) from exc
    if new_password == current_password:
        raise ValidationFailed("new_password", "La nueva contraseña debe ser distinta de la actual.")

    user.password_hash = hash_password(new_password)
    others = db.scalars(select(UserSession).where(
        UserSession.admin_user_id == user.id, UserSession.revoked_at.is_(None), UserSession.id != current_session_id)).all()
    for row in others:
        row.revoked_at = now
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == user.email))
    audit.record(db, action="update", entity_type="admin_user", entity_id=str(user.id), admin_user_id=user.id,
                 after={"password_changed": True, "revoked_other_sessions": len(others)}, ip_address=ip)
    db.commit()
    return len(others)


# ---------------------------------------------------------------- administración (scripts)
def create_admin(db: Session, *, email: str, password: str) -> AdminUser:
    """Crea el único administrador. Lanza ValueError si los datos no son válidos o ya existe uno."""
    email_n = validate_email(email)
    validate_password_strength(password)
    if db.scalar(select(func.count()).select_from(AdminUser)):
        raise ValueError("Ya existe un administrador. Usa --reset-password para cambiar su contraseña.")
    user = AdminUser(email=email_n, password_hash=hash_password(password), role=ROLE_OWNER, status=STATUS_ACTIVE)
    db.add(user)
    db.flush()
    audit.record(
        db, action="create", entity_type="admin_user", entity_id=str(user.id), admin_user_id=user.id,
        after={"email": email_n},
    )
    db.commit()
    return user


def ensure_owner(db: Session, *, email: str, password: str) -> str | None:
    """Recuperación del acceso en despliegues sin terminal (Vercel): deja la cuenta `email` como propietaria activa con
    `password` (la crea si no existe). Idempotente: si ya lo es y la contraseña coincide, no toca nada (así no cierra
    sesiones en cada arranque). Devuelve "created", "updated" o None. Lanza ValueError si los datos no son válidos."""
    email_n = validate_email(email)
    validate_password_strength(password)
    user = db.scalar(select(AdminUser).where(AdminUser.email == email_n))
    if user is None:
        user = AdminUser(email=email_n, password_hash=hash_password(password), role=ROLE_OWNER, status=STATUS_ACTIVE)
        db.add(user)
        db.flush()
        audit.record(db, action="create", entity_type="admin_user", entity_id=str(user.id), admin_user_id=user.id,
                     after={"email": email_n, "via": "bootstrap"})
        db.commit()
        return "created"
    if (user.role == ROLE_OWNER and user.status == STATUS_ACTIVE and user.is_active
            and verify_password(user.password_hash, password)):
        return None
    before = {"role": user.role, "status": user.status, "is_active": user.is_active}
    user.role, user.status, user.is_active = ROLE_OWNER, STATUS_ACTIVE, True
    user.approval_token_hash = None
    user.approval_expires_at = None
    if not verify_password(user.password_hash, password):
        user.password_hash = hash_password(password)
        for row in db.scalars(select(UserSession).where(UserSession.admin_user_id == user.id, UserSession.revoked_at.is_(None))):
            row.revoked_at = utcnow()
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == email_n))
    audit.record(db, action="update", entity_type="admin_user", entity_id=str(user.id), admin_user_id=user.id,
                 before=before, after={"role": ROLE_OWNER, "status": STATUS_ACTIVE, "is_active": True, "via": "bootstrap"})
    db.commit()
    return "updated"


def reset_password(db: Session, *, email: str, password: str) -> AdminUser:
    """Cambia la contraseña, revoca todas las sesiones y limpia bloqueos."""
    email_n = validate_email(email)
    validate_password_strength(password)
    user = db.scalar(select(AdminUser).where(AdminUser.email == email_n))
    if user is None:
        raise ValueError("No existe un administrador con ese correo.")
    user.password_hash = hash_password(password)
    now = utcnow()
    for row in db.scalars(
        select(UserSession).where(UserSession.admin_user_id == user.id, UserSession.revoked_at.is_(None))
    ):
        row.revoked_at = now
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == email_n))
    audit.record(
        db, action="update", entity_type="admin_user", entity_id=str(user.id), admin_user_id=user.id,
        after={"password_changed": True},
    )
    db.commit()
    return user
