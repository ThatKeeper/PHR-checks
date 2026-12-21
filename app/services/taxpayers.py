"""Directorio de contribuyentes (RNC/cédula → nombre), equivalente a la hoja «BD» del control 606 en Excel.

Fuentes, de mayor a menor prioridad: `manual` (escrito por una persona) > `dgii` (listado oficial de RNC) >
`excel` (importado de un control en Excel) > `app` (aprendido de una compra o venta guardada). Una fuente de menor
prioridad nunca sobrescribe el nombre puesto por otra de mayor prioridad.
"""
import io
import logging
import re
import zipfile
from typing import Iterable, Iterator

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.errors import ValidationFailed
from app.models import Taxpayer
from app.models.mixins import utcnow

log = logging.getLogger(__name__)

PRIORITY = {"app": 0, "excel": 1, "dgii": 2, "manual": 3}
_BATCH = 2_000


def clean_rnc(raw) -> str | None:
    """Solo dígitos; 9 (RNC) u 11 (cédula). Excel guarda los RNC como número: 130285179.0 → 130285179."""
    if raw is None:
        return None
    text = str(raw).strip()
    if re.fullmatch(r"\d+\.0+", text):
        text = text.split(".")[0]
    text = re.sub(r"[\s\-]", "", text)
    if not text.isdigit():
        return None
    if len(text) in (8, 10):  # Excel se come el cero inicial de algunas cédulas/RNC
        text = "0" + text
    return text if len(text) in (9, 11) else None


def clean_name(raw) -> str | None:
    if raw is None:
        return None
    name = re.sub(r"\s+", " ", str(raw)).strip()
    return name[:250] or None


def search(db: Session, q: str | None, limit: int = 20) -> list[Taxpayer]:
    return search_page(db, q, limit, 0)[0]


def search_page(db: Session, q: str | None, limit: int = 25, offset: int = 0) -> tuple[list[Taxpayer], int]:
    from sqlalchemy import func

    stmt = select(Taxpayer)
    if q and q.strip():
        text = q.strip()
        digits = re.sub(r"\D", "", text)
        conditions = [Taxpayer.name.ilike(f"%{text}%")]
        if digits:
            conditions.append(Taxpayer.rnc.like(f"{digits}%"))
        stmt = stmt.where(or_(*conditions))
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = db.scalars(stmt.order_by(Taxpayer.name).limit(max(1, min(limit, 200))).offset(max(0, offset)))
    return list(rows), total


def suggest(db: Session, q: str, limit: int = 8) -> list[Taxpayer]:
    """Sugerencias mientras se escribe. Sin contar totales y usando los índices: responde rápido aunque el directorio
    tenga el listado completo de la DGII. Con dígitos busca por el comienzo del RNC; con letras, por nombre."""
    text = " ".join(q.split())
    digits = re.sub(r"[\s\-]", "", text)
    if digits.isdigit():
        if len(digits) > 11:
            return []
        upper = str(int(digits) + 1).zfill(len(digits))      # rango sobre la clave primaria: 1015 → [1015, 1016)
        stmt = select(Taxpayer).where(Taxpayer.rnc >= digits)
        if len(upper) == len(digits):
            stmt = stmt.where(Taxpayer.rnc < upper)
        return list(db.scalars(stmt.order_by(Taxpayer.rnc).limit(limit)))
    if len(text) < 2:
        return []
    safe = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    rows = list(db.scalars(select(Taxpayer).where(Taxpayer.name.ilike(f"{safe}%", escape="\\")).order_by(Taxpayer.name).limit(limit)))
    if len(rows) < limit:      # completa con quienes tienen todas las palabras, en cualquier orden
        words = [w for w in safe.split() if len(w) > 1]
        if words:
            more = select(Taxpayer).where(*(Taxpayer.name.ilike(f"%{w}%", escape="\\") for w in words))
            if rows:
                more = more.where(Taxpayer.rnc.not_in([r.rnc for r in rows]))
            rows += db.scalars(more.order_by(Taxpayer.name).limit(limit - len(rows)))
    return rows


def get(db: Session, rnc: str) -> Taxpayer | None:
    value = clean_rnc(rnc)
    return db.get(Taxpayer, value) if value else None


def count(db: Session) -> int:
    from sqlalchemy import func
    return int(db.scalar(select(func.count()).select_from(Taxpayer)) or 0)


def save(db: Session, rnc: str, name: str, source: str = "manual") -> Taxpayer:
    value = clean_rnc(rnc)
    if not value:
        raise ValidationFailed("rnc", "Debe tener 9 dígitos (RNC) u 11 (cédula), solo números.")
    label = clean_name(name)
    if not label:
        raise ValidationFailed("name", "Escribe el nombre del contribuyente.")
    row = db.get(Taxpayer, value)
    if row is None:
        row = Taxpayer(rnc=value, name=label, source=source)
        db.add(row)
    elif PRIORITY[source] >= PRIORITY.get(row.source, 0):
        row.name, row.source, row.updated_at = label, source, utcnow()
    db.commit()
    return row


def delete(db: Session, rnc: str) -> bool:
    row = get(db, rnc)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def learn_taxpayer(db: Session, rnc: str | None, name: str | None) -> None:
    """Al guardar una compra o venta, recuerda el nombre del tercero para autocompletarlo después.
    Nunca rompe el guardado: es una ayuda, no un requisito."""
    value, label = clean_rnc(rnc), clean_name(name)
    if not value or not label:
        return
    try:
        if db.get(Taxpayer, value) is None:
            db.add(Taxpayer(rnc=value, name=label, source="app"))
            db.commit()
    except Exception:  # pragma: no cover - condición de carrera o base de solo lectura
        db.rollback()
        log.warning("No se pudo recordar el contribuyente %s", value)


def bulk_upsert(db: Session, rows: Iterable[tuple[str, str]], source: str) -> dict:
    """Inserta o actualiza en lotes. Devuelve cuántos se agregaron, actualizaron u omitieron."""
    stats = {"added": 0, "updated": 0, "skipped": 0}
    batch: dict[str, str] = {}

    def flush():
        if not batch:
            return
        existing = {t.rnc: t for t in db.scalars(select(Taxpayer).where(Taxpayer.rnc.in_(list(batch))))}
        now = utcnow()
        for rnc, name in batch.items():
            row = existing.get(rnc)
            if row is None:
                db.add(Taxpayer(rnc=rnc, name=name, source=source, updated_at=now))
                stats["added"] += 1
            elif PRIORITY[source] >= PRIORITY.get(row.source, 0) and row.name != name:
                row.name, row.source, row.updated_at = name, source, now
                stats["updated"] += 1
            else:
                stats["skipped"] += 1
        db.commit()
        batch.clear()

    for raw_rnc, raw_name in rows:
        rnc, name = clean_rnc(raw_rnc), clean_name(raw_name)
        if not rnc or not name:
            stats["skipped"] += 1
            continue
        batch[rnc] = name
        if len(batch) >= _BATCH:
            flush()
    flush()
    return stats


# ---------------------------------------------------------------- listado oficial de RNC de la DGII
def _dgii_lines(content: bytes, filename: str) -> Iterator[str]:
    if filename.lower().endswith(".zip") or content[:2] == b"PK":
        try:
            archive = zipfile.ZipFile(io.BytesIO(content))
        except zipfile.BadZipFile as exc:
            raise ValidationFailed("file", "El archivo ZIP está dañado.") from exc
        names = [n for n in archive.namelist() if n.lower().endswith((".txt", ".csv"))]
        if not names:
            raise ValidationFailed("file", "El ZIP no contiene el archivo de texto del listado de RNC.")
        info = archive.getinfo(names[0])
        if info.file_size > 600 * 1024 * 1024:
            raise ValidationFailed("file", "El listado descomprimido es demasiado grande.")
        with archive.open(info) as handle:
            for raw in io.TextIOWrapper(handle, encoding="latin-1", errors="replace"):
                yield raw
        return
    yield from content.decode("latin-1", errors="replace").splitlines()


def parse_dgii_listing(content: bytes, filename: str) -> Iterator[tuple[str, str]]:
    """Listado «DGII_RNC» (descarga pública de la DGII): RNC|RAZÓN SOCIAL|NOMBRE COMERCIAL|… separado por «|»."""
    for line in _dgii_lines(content, filename):
        parts = line.rstrip("\r\n").split("|")
        if len(parts) < 2:
            continue
        name = parts[1].strip() or (parts[2].strip() if len(parts) > 2 else "")
        yield parts[0], name


def import_dgii_listing(db: Session, content: bytes, filename: str) -> dict:
    stats = bulk_upsert(db, parse_dgii_listing(content, filename), "dgii")
    if not stats["added"] and not stats["updated"] and not stats["skipped"]:
        raise ValidationFailed("file", "No se reconoció el formato del listado de RNC de la DGII.")
    return stats
