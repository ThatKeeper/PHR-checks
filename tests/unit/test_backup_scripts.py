"""Prueba de extremo a extremo de los scripts de copia/restauración con un PostgreSQL SIMULADO.

Qué se prueba de verdad: empaquetado, cifrado AES-256, sumas SHA-256, detección de frase incorrecta y de copias
manipuladas, restauración de documentos, comprobación de integridad y retención.
Qué NO se prueba aquí: `pg_dump`/`pg_restore`/`psql` reales. Eso lo cubre `scripts/verify_restore.sh` contra el
PostgreSQL real (docs/recuperacion.md) y debe ejecutarse en el servidor.
"""
import hashlib
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"

FAKE = r"""#!/bin/sh
# Simula pg_dump, pg_restore, psql, createdb y dropdb. El "estado" de la base es $FAKE_DIR/<base>.docs (líneas clave|sha).
name=$(basename "$0")
db_file() { echo "$FAKE_DIR/${1:-main}.docs"; }
case "$name" in
  pg_dump)
    if [ "${1:-}" = "--version" ]; then echo "pg_dump (PostgreSQL) 16.6"; exit 0; fi
    [ -n "${FAKE_FAIL_DUMP:-}" ] && { echo "pg_dump: simulated failure" >&2; exit 1; }
    while [ $# -gt 0 ]; do [ "$1" = "--file" ] && out="$2"; shift; done
    { echo "-- FAKE DUMP"; cat "$(db_file main)"; } > "$out" ;;
  pg_restore)
    while [ $# -gt 0 ]; do case "$1" in -f) out="$2"; shift ;; *) dump="$1" ;; esac; shift; done
    cp "$dump" "$out" ;;
  createdb) : > "$(db_file "$1")" ;;
  dropdb) shift; rm -f "$(db_file "${1:-x}")" ;;
  psql)
    target=main; sql=""; file=""
    while [ $# -gt 0 ]; do case "$1" in -d) target="$2"; shift ;; -c) sql="$2"; shift ;; -f) file="$2"; shift ;; esac; shift; done
    if [ -n "$file" ]; then grep '|' "$file" > "$(db_file "$target")" || : > "$(db_file "$target")"; exit 0; fi
    if [ -z "$sql" ]; then   # script por stdin (restauración real): guarda las líneas de documentos
      cat > "$FAKE_DIR/stdin.sql"; grep '|' "$FAKE_DIR/stdin.sql" > "$(db_file main)" || : > "$(db_file main)"; exit 0; fi
    case "$sql" in
      *pg_stat_activity*) echo "${FAKE_CONNECTIONS:-0}" ;;
      *alembic_version*) echo "0003_unique_active_rnc" ;;
      *"FROM documents ORDER"*) cat "$(db_file "$target")" ;;
      *"count(*) FROM documents"*) wc -l < "$(db_file "$target")" | tr -d ' ' ;;
      *"count(*) FROM"*) echo 3 ;;
    esac ;;
esac
"""


def _env(tmp_path: Path, **extra) -> dict:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(exist_ok=True)
    for name in ("pg_dump", "pg_restore", "psql", "createdb", "dropdb"):
        path = fake_bin / name
        path.write_text(FAKE)
        path.chmod(0o755)
    (tmp_path / "fake").mkdir(exist_ok=True)
    env = {
        **os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}", "FAKE_DIR": str(tmp_path / "fake"),
        "PGHOST": "db", "PGUSER": "u", "PGPASSWORD": "p", "PGDATABASE": "main",
        "BACKUP_DIR": str(tmp_path / "backups"), "STORAGE_ROOT": str(tmp_path / "storage"),
        "STATUS_DIR": str(tmp_path / "status"), "BACKUP_PASSPHRASE": "frase-de-prueba-larga", "BACKUP_PBKDF2_ITER": "1000",
        "RESTORE_CHOWN": f"{os.getuid()}:{os.getgid()}",
    }
    env.update(extra)
    return env


def _seed(tmp_path: Path, docs: dict[str, bytes]) -> None:
    """Crea los archivos en el almacenamiento y el estado de la base simulada con sus SHA-256."""
    (tmp_path / "status").mkdir(exist_ok=True)
    lines = []
    for key, content in docs.items():
        path = tmp_path / "storage" / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        lines.append(f"{key}|{hashlib.sha256(content).hexdigest()}")
    (tmp_path / "fake").mkdir(exist_ok=True)
    (tmp_path / "fake" / "main.docs").write_text("\n".join(lines) + ("\n" if lines else ""))


def _run(script: str, env: dict, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", str(SCRIPTS / script), *args], env=env, capture_output=True, text=True, input=stdin, timeout=120)


def _only_backup(tmp_path: Path) -> Path:
    files = sorted((tmp_path / "backups").glob("phr-*.tar*"))
    files = [f for f in files if not f.name.endswith(".sha256")]
    assert len(files) == 1, files
    return files[0]


DOCS = {"clients/c1/2026/facturas/a.pdf": b"%PDF-1.4 contenido A", "clients/c1/2026/otros/b.png": b"PNG-B" * 100}


@pytest.fixture(autouse=True)
def _need_tools():
    for tool in ("openssl", "tar", "sha256sum", "sh"):
        if shutil.which(tool) is None:
            pytest.skip(f"Falta {tool}")


def test_backup_is_encrypted_checksummed_and_readable(tmp_path):
    env = _env(tmp_path)
    _seed(tmp_path, DOCS)
    r = _run("backup.sh", env)
    assert r.returncode == 0, r.stdout + r.stderr
    f = _only_backup(tmp_path)
    assert f.name.endswith(".tar.enc")
    raw = f.read_bytes()
    assert raw[:8] == b"Salted__"                      # formato de openssl enc con sal
    assert b"FAKE DUMP" not in raw and b"%PDF" not in raw   # nada legible: está cifrado
    assert (f.parent / (f.name + ".sha256")).read_text().split()[0] == hashlib.sha256(raw).hexdigest()
    assert oct(f.stat().st_mode & 0o777) == "0o600"    # umask 077: solo el propietario
    status = (tmp_path / "status" / "last_backup.json").read_text()
    assert '"ok": true' in status and '"encrypted": true' in status and f.name in status
    assert not list((tmp_path / "backups").glob(".work-*"))   # sin restos temporales


def test_backup_refuses_without_passphrase(tmp_path):
    env = _env(tmp_path, BACKUP_PASSPHRASE="")
    _seed(tmp_path, DOCS)
    r = _run("backup.sh", env)
    assert r.returncode != 0 and "BACKUP_PASSPHRASE" in (r.stdout + r.stderr)
    assert not list((tmp_path / "backups").glob("phr-*"))
    assert '"ok": false' in (tmp_path / "status" / "last_backup.json").read_text()


def test_failed_dump_leaves_no_partial_backup_and_reports_failure(tmp_path):
    env = _env(tmp_path, FAKE_FAIL_DUMP="1")
    _seed(tmp_path, DOCS)
    r = _run("backup.sh", env)
    assert r.returncode != 0
    assert not list((tmp_path / "backups").glob("phr-*"))
    assert not list((tmp_path / "backups").glob(".work-*"))
    assert '"ok": false' in (tmp_path / "status" / "last_backup.json").read_text()


def test_verify_restore_ok_and_detects_wrong_passphrase(tmp_path):
    env = _env(tmp_path)
    _seed(tmp_path, DOCS)
    assert _run("backup.sh", env).returncode == 0
    ok = _run("verify_restore.sh", env)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert "VERIFICACIÓN CORRECTA" in ok.stdout and "2 en la base, 0 faltantes, 0 con SHA-256 distinto" in ok.stdout
    bad = _run("verify_restore.sh", {**env, "BACKUP_PASSPHRASE": "otra-frase-distinta"})
    assert bad.returncode != 0 and "VERIFICACIÓN" in bad.stderr + bad.stdout


def test_verify_detects_tampered_backup(tmp_path):
    env = _env(tmp_path)
    _seed(tmp_path, DOCS)
    assert _run("backup.sh", env).returncode == 0
    f = _only_backup(tmp_path)
    data = bytearray(f.read_bytes())
    data[len(data) // 2] ^= 0xFF
    f.write_bytes(bytes(data))
    r = _run("verify_restore.sh", env, str(f))
    assert r.returncode != 0
    assert "sha256" in (r.stdout + r.stderr).lower() or "SHA-256" in (r.stdout + r.stderr)


def test_verify_detects_document_missing_from_backup(tmp_path):
    """La base referencia un documento cuyo archivo ya no estaba al hacer la copia."""
    env = _env(tmp_path)
    _seed(tmp_path, DOCS)
    (tmp_path / "storage" / "clients/c1/2026/otros/b.png").unlink()
    assert _run("backup.sh", env).returncode == 0
    r = _run("verify_restore.sh", env)
    assert r.returncode != 0
    assert "FALTA el archivo del documento: clients/c1/2026/otros/b.png" in r.stdout + r.stderr


def test_restore_replaces_database_and_documents(tmp_path):
    env = _env(tmp_path)
    _seed(tmp_path, DOCS)
    assert _run("backup.sh", env).returncode == 0
    backup = _only_backup(tmp_path)
    # Desastre: se pierde un documento y otro se corrompe, y aparece uno nuevo que no estaba en la copia.
    (tmp_path / "storage" / "clients/c1/2026/facturas/a.pdf").unlink()
    (tmp_path / "storage" / "clients/c1/2026/otros/b.png").write_bytes(b"corrupto")
    (tmp_path / "storage" / "clients/c1/2026/otros/nuevo.pdf").write_bytes(b"%PDF nuevo")
    (tmp_path / "fake" / "main.docs").write_text("clients/x|0000\n")

    r = _run("restore.sh", env, str(backup), "--yes", "--skip-safety-backup")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "RESTAURACIÓN COMPLETA Y VERIFICADA" in r.stdout
    assert (tmp_path / "storage" / "clients/c1/2026/facturas/a.pdf").read_bytes() == DOCS["clients/c1/2026/facturas/a.pdf"]
    assert (tmp_path / "storage" / "clients/c1/2026/otros/b.png").read_bytes() == DOCS["clients/c1/2026/otros/b.png"]
    assert not (tmp_path / "storage" / "clients/c1/2026/otros/nuevo.pdf").exists()   # el estado queda como en la copia
    assert (tmp_path / "fake" / "main.docs").read_text().count("|") == 2             # la base volvió al estado de la copia
    assert not (tmp_path / "storage" / ".restore-tmp").exists()


def test_restore_makes_safety_backup_first(tmp_path):
    env = _env(tmp_path)
    _seed(tmp_path, DOCS)
    assert _run("backup.sh", env).returncode == 0
    backup = _only_backup(tmp_path)
    import time

    time.sleep(1.1)   # el nombre lleva segundos: la copia previa debe ser otro archivo
    r = _run("restore.sh", env, str(backup), "--yes")
    assert r.returncode == 0, r.stdout + r.stderr
    assert len([f for f in (tmp_path / "backups").glob("phr-*.tar.enc")]) == 2


def test_restore_refuses_when_app_connected_and_without_confirmation(tmp_path):
    env = _env(tmp_path)
    _seed(tmp_path, DOCS)
    assert _run("backup.sh", env).returncode == 0
    backup = _only_backup(tmp_path)
    busy = _run("restore.sh", {**env, "FAKE_CONNECTIONS": "2"}, str(backup), "--yes", "--skip-safety-backup")
    assert busy.returncode != 0 and "conexión" in busy.stdout + busy.stderr
    no = _run("restore.sh", env, str(backup), "--skip-safety-backup", stdin="no\n")
    assert no.returncode != 0 and "Cancelado" in no.stdout + no.stderr
    assert (tmp_path / "storage" / "clients/c1/2026/facturas/a.pdf").exists()   # no se tocó nada


def test_restore_aborts_on_wrong_passphrase_without_touching_data(tmp_path):
    env = _env(tmp_path)
    _seed(tmp_path, DOCS)
    assert _run("backup.sh", env).returncode == 0
    backup = _only_backup(tmp_path)
    (tmp_path / "storage" / "clients/c1/2026/facturas/a.pdf").write_bytes(b"estado actual")
    r = _run("restore.sh", {**env, "BACKUP_PASSPHRASE": "incorrecta-incorrecta"}, str(backup), "--yes", "--skip-safety-backup")
    assert r.returncode != 0
    assert (tmp_path / "storage" / "clients/c1/2026/facturas/a.pdf").read_bytes() == b"estado actual"


def test_retention_deletes_old_but_keeps_minimum(tmp_path):
    env = _env(tmp_path, BACKUP_KEEP_DAYS="7", BACKUP_KEEP_MIN="2")
    _seed(tmp_path, DOCS)
    backups = tmp_path / "backups"
    backups.mkdir()
    for stamp in ("20200101T000000Z", "20200102T000000Z", "20200103T000000Z", "20200104T000000Z"):
        (backups / f"phr-{stamp}.tar.enc").write_bytes(b"x")
        (backups / f"phr-{stamp}.tar.enc.sha256").write_text("x")
    (backups / "notas.txt").write_text("no es una copia: no se toca")
    assert _run("backup.sh", env).returncode == 0
    left = sorted(p.name for p in backups.glob("phr-*.tar.enc"))
    assert len(left) == 2                       # BACKUP_KEEP_MIN: las 2 más recientes (la nueva + la 2020-01-04)
    assert "phr-20200104T000000Z.tar.enc" in left and "phr-20200101T000000Z.tar.enc" not in left
    assert not (backups / "phr-20200101T000000Z.tar.enc.sha256").exists()
    assert (backups / "notas.txt").exists()


def test_unencrypted_backup_only_when_explicitly_allowed(tmp_path):
    env = _env(tmp_path, BACKUP_PASSPHRASE="", BACKUP_ALLOW_UNENCRYPTED="true")
    _seed(tmp_path, DOCS)
    assert _run("backup.sh", env).returncode == 0
    f = _only_backup(tmp_path)
    assert f.name.endswith(".tar") and not f.name.endswith(".enc")
    with tarfile.open(f) as tar:
        assert {"db.dump", "storage.tar.gz", "row_counts.txt", "manifest.json", "SHA256SUMS"} <= set(tar.getnames())
    assert '"encrypted": false' in (tmp_path / "status" / "last_backup.json").read_text()
