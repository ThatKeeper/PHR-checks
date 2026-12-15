#!/bin/sh
# Prueba de restauración SIN tocar la base ni los documentos reales: restaura la copia en una base temporal y en una
# carpeta temporal, comprueba integridad y la elimina. Hazlo periódicamente (ver docs/recuperacion.md).
#
#   docker compose --profile tools run --rm verify /backups/phr-AAAAMMDDTHHMMSSZ.tar.enc
set -eu
umask 077
SCRIPT_NAME=verify
. "$(dirname "$0")/backup_lib.sh"

FILE="${1:-}"
if [ -z "$FILE" ]; then   # sin argumento: la copia más reciente
    FILE=$(ls -1 "$BACKUP_DIR" 2>/dev/null | grep '^phr-[0-9TZ]*\.tar\(\.enc\)\?$' | sort | tail -1 || true)
    [ -n "$FILE" ] || die "No hay copias en $BACKUP_DIR."
    FILE="$BACKUP_DIR/$FILE"
fi
[ -f "$FILE" ] || die "No existe el archivo: $FILE"
load_passphrase

SCRATCH="phr_verify_$(date -u +%Y%m%d%H%M%S)"
TMP=$(mktemp -d)
cleanup() {
    rc=$?
    dropdb --if-exists "$SCRATCH" >/dev/null 2>&1 || true
    rm -rf "$TMP"
    [ "$rc" -eq 0 ] || log "VERIFICACIÓN FALLIDA (código $rc)." >&2
}
trap cleanup EXIT

if [ -f "$FILE.sha256" ]; then
    (cd "$(dirname "$FILE")" && sha256sum -c "$(basename "$FILE").sha256" >/dev/null 2>&1) || die "El archivo no coincide con su .sha256."
    log "Suma SHA-256 del archivo correcta."
fi
extract_bundle "$FILE" "$TMP"

log "Restaurando en la base temporal $SCRATCH…"
createdb "$SCRATCH"
pg_restore --no-owner --no-privileges --exit-on-error -f "$TMP/restore.sql" "$TMP/db.dump"
psql -X -q -v ON_ERROR_STOP=1 -d "$SCRATCH" -f "$TMP/restore.sql" >/dev/null

mkdir -p "$TMP/storage"
tar -xzf "$TMP/storage.tar.gz" -C "$TMP/storage"

log "Conteos (copia → restaurado):"
mismatch=0
while read -r table expected; do
    got=$(psql -X -At -d "$SCRATCH" -c "SELECT count(*) FROM $table" 2>/dev/null || echo null)
    flag=""; [ "$got" = "$expected" ] || { flag="  <-- distinto"; mismatch=1; }
    printf '    %-18s %8s → %-8s%s\n' "$table" "$expected" "$got" "$flag"
done < "$TMP/row_counts.txt"
[ "$mismatch" -eq 0 ] || log "AVISO: algún conteo difiere. Si la aplicación estaba en uso mientras se copiaba, es normal (se registraron datos entre el volcado y el conteo)."

REV=$(psql -X -At -d "$SCRATCH" -c "SELECT version_num FROM alembic_version" 2>/dev/null || true)
[ -n "$REV" ] || die "La base restaurada no tiene alembic_version: no parece una base de PHR Consultas."
log "Revisión de migraciones restaurada: $REV"

check_storage_integrity "$TMP/storage" "$SCRATCH" || die "Los documentos no coinciden con la base."
log "VERIFICACIÓN CORRECTA: la copia se descifra, se restaura y sus documentos están íntegros."
