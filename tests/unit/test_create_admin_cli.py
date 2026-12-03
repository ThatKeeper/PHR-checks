"""`scripts.create_admin --password-stdin` (lo usa el instalador de Windows): la contraseña nunca viaja como argumento."""
import io

import pytest
from sqlalchemy import func, select

from app.core.database import SessionLocal
from app.models import AdminUser
from scripts import create_admin


def _count() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(AdminUser))


def test_password_from_stdin_creates_admin(monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("una-contraseña-larga-123\r\n"))  # fin de línea de Windows incluido
    assert create_admin.main(["--email", "Admin@Phr.Test", "--password-stdin"]) == 0
    assert _count() == 1
    with SessionLocal() as db:
        from app.core.security import verify_password
        user = db.scalar(select(AdminUser))
        assert user.email == "admin@phr.test"
        assert verify_password(user.password_hash, "una-contraseña-larga-123")  # sin el \r\n


def test_short_password_is_rejected(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("corta\n"))
    assert create_admin.main(["--email", "a@b.co", "--password-stdin"]) == 1
    assert _count() == 0


def test_second_admin_is_refused(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("una-contraseña-larga-123\n"))
    assert create_admin.main(["--email", "a@b.co", "--password-stdin"]) == 0
    monkeypatch.setattr("sys.stdin", io.StringIO("otra-contraseña-larga-456\n"))
    assert create_admin.main(["--email", "c@d.co", "--password-stdin"]) == 1
    assert "Ya existe un administrador" in capsys.readouterr().err  # el instalador reconoce este mensaje
    assert _count() == 1
