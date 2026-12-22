"""Perfil propio: nombre visible y foto. La foto se vuelve a codificar siempre (JPEG cuadrado pequeño, sin metadatos)."""
import io
import uuid

from PIL import Image, ImageOps
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFound, ValidationFailed
from app.models import AdminUser, UserAvatar
from app.models.mixins import as_utc, utcnow
from app.services import audit
from app.services.documents.file_types import InvalidFile
from app.services.records import Actor
from app.services.scanner.scan_to_pdf import normalize_page

MAX_BYTES = 4 * 1024 * 1024      # cabe en el límite por petición de Vercel; el navegador ya la envía reducida
SIZE = 256


def versions(db: Session, user_ids=None) -> dict[uuid.UUID, int]:
    """id → marca de la foto (para la dirección: cambia con cada foto nueva y así no queda la vieja en caché)."""
    stmt = select(UserAvatar.admin_user_id, UserAvatar.updated_at)
    if user_ids is not None:
        stmt = stmt.where(UserAvatar.admin_user_id.in_(list(user_ids)))
    return {uid: int(as_utc(at).timestamp() * 1000) for uid, at in db.execute(stmt)}


def set_name(db: Session, user: AdminUser, actor: Actor, name: str) -> None:
    clean = " ".join(name.split())
    if not 2 <= len(clean) <= 150 or not clean.isprintable():
        raise ValidationFailed("full_name", "Escribe un nombre de 2 a 150 caracteres.")
    before = user.full_name
    user.full_name = clean
    audit.record(db, action="update", entity_type="profile", entity_id=str(user.id), admin_user_id=actor.admin_user_id,
                 before={"full_name": before}, after={"full_name": clean}, ip_address=actor.ip_address)
    db.commit()


def set_avatar(db: Session, user: AdminUser, actor: Actor, data: bytes) -> None:
    try:
        page = normalize_page(data)
    except InvalidFile as exc:
        raise ValidationFailed("file", "Ese archivo no es una imagen válida. Usa una foto JPG, PNG o WEBP.") from exc
    out = io.BytesIO()
    ImageOps.fit(page, (SIZE, SIZE), Image.LANCZOS).save(out, format="JPEG", quality=86)
    row = db.get(UserAvatar, user.id)
    if row:
        row.image = out.getvalue()
        row.updated_at = utcnow()      # aunque la imagen sea idéntica, la dirección cambia
    else:
        db.add(UserAvatar(admin_user_id=user.id, image=out.getvalue()))
    audit.record(db, action="update", entity_type="profile", entity_id=str(user.id), admin_user_id=actor.admin_user_id,
                 after={"avatar": "nueva"}, ip_address=actor.ip_address)
    db.commit()


def remove_avatar(db: Session, user: AdminUser, actor: Actor) -> None:
    row = db.get(UserAvatar, user.id)
    if row is None:
        return
    db.delete(row)
    audit.record(db, action="update", entity_type="profile", entity_id=str(user.id), admin_user_id=actor.admin_user_id,
                 after={"avatar": "quitada"}, ip_address=actor.ip_address)
    db.commit()


def get_avatar(db: Session, user_id: uuid.UUID) -> bytes:
    row = db.get(UserAvatar, user_id)
    if row is None:
        raise NotFound("Esa cuenta no tiene foto.")
    return row.image
