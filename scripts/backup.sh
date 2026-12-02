#!/bin/sh
# Copia de seguridad coherente de PostgreSQL + documentos, cifrada y verificada.
#
#   docker compose --profile tools run --rm backup
#
# Orden: 1) base de datos, 2) documentos. Si llega un documento nuevo entre ambos pasos, queda un archivo "huérfano" en la
# copia (inofensivo). El orden inverso dejaría filas de la base sin su archivo, que es peor.
# Resultado: $BACKUP_DIR/phr-AAAAMMDDTHHMMSSZ.tar.enc (+ .sha256). Sin frase de paso NO se crea copia
# (salvo BACKUP_ALLOW_UNENCRYPTED=true, no recomendado).
set -eu
umask 077
SCRIPT_NAME=backup
. "$(dirname "$0")/backup_lib.sh"

SUCCESS=false; WORK=""; FINAL_NAME=""
cleanup() {
    rc=$?
    [ -n "$WORK" ] && rm -rf "$WORK"
    [ -n "$FINAL_NAME" ] && rm -f "$BACKUP_DIR/$FINAL_NAME.part"
    if [ "$SUCCESS" != "true" ]; then
        write_status false "" 0 0
        log "La copia de seguridad FALLÓ (código $rc)." >&2
    fi
    return 0
}
trap cleanup EXIT   # se instala ANTES de cualquier validación: todo fallo (incluida mala configuración) queda registrado

load_passphrase
if [ -z "${BACKUP_PASSPHRASE:-}" ] && [ "${BACKUP_ALLOW_UNENCRYPTED:-false}" != "true" ]; then
    die "Define BACKUP_PASSPHRASE (copias cifradas). Solo para pruebas: BACKUP_ALLOW_UNENCRYPTED=true."
fi
[ -d "$STORAGE_ROOT" ] || die "No existe STORAGE_ROOT ($STORAGE_ROOT)."
mkdir -p "$BACKUP_DIR"

TS=$(date -u +%Y%m%dT%H%M%SZ)
WORK="$BACKUP_DIR/.work-$TS"
FINAL_NAME="phr-$TS.tar"; if [ -n "${BACKUP_PASSPHRASE:-}" ]; then FINAL_NAME="$FINAL_NAME.enc"; fi
mkdir -p "$WORK"

log "1/5 Volcado de PostgreSQL ($PGDATABASE)…"
pg_dump --format=custom --no-owner --no-privileges --file "$WORK/db.dump"

: > "$WORK/row_counts.txt"
for t in $COUNT_TABLES; do
    n=$(psql -X -At -c "SELECT count(*) FROM $t" 2>/dev/null || echo null)
    printf '%s %s\n' "$t" "$n" >> "$WORK/row_counts.txt"
done

log "2/5 Archivo de documentos ($STORAGE_ROOT)…"
tar -C "$STORAGE_ROOT" -czf "$WORK/storage.tar.gz" .
FILES=$(tar -tzf "$WORK/storage.tar.gz" | grep -vc '/$' || true)

log "3/5 Manifiesto y sumas SHA-256…"
sha() { sha256sum "$1" | cut -d' ' -f1; }
size() { wc -c < "$1" | tr -d ' '; }
cat > "$WORK/manifest.json" <<JSON
{
  "format": 1,
  "created_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "database": "$PGDATABASE",
  "pg_dump": "$(pg_dump --version | head -1)",
  "db_dump": {"sha256": "$(sha "$WORK/db.dump")", "bytes": $(size "$WORK/db.dump")},
  "storage": {"sha256": "$(sha "$WORK/storage.tar.gz")", "bytes": $(size "$WORK/storage.tar.gz"), "files": $FILES},
  "encrypted": $([ -n "${BACKUP_PASSPHRASE:-}" ] && echo true || echo false)
}
JSON
(cd "$WORK" && sha256sum db.dump storage.tar.gz row_counts.txt manifest.json > SHA256SUMS)

log "4/5 Empaquetado${BACKUP_PASSPHRASE:+ y cifrado (AES-256, PBKDF2)}…"
tar -C "$WORK" -cf "$WORK/bundle.tar" db.dump storage.tar.gz row_counts.txt manifest.json SHA256SUMS
if [ -n "${BACKUP_PASSPHRASE:-}" ]; then
    encrypt_file "$WORK/bundle.tar" "$BACKUP_DIR/$FINAL_NAME.part"
else
    cp "$WORK/bundle.tar" "$BACKUP_DIR/$FINAL_NAME.part"
fi
mv "$BACKUP_DIR/$FINAL_NAME.part" "$BACKUP_DIR/$FINAL_NAME"
(cd "$BACKUP_DIR" && sha256sum "$FINAL_NAME" > "$FINAL_NAME.sha256")

log "5/5 Comprobando que la copia se puede leer…"
decrypt_to_stdout "$BACKUP_DIR/$FINAL_NAME" | tar -tf - >/dev/null || die "La copia recién creada no se puede leer."
BYTES=$(size "$BACKUP_DIR/$FINAL_NAME")

# Retención: borra copias más antiguas que BACKUP_KEEP_DAYS, pero conserva siempre al menos BACKUP_KEEP_MIN.
CUTOFF=$(date -u -d "@$(( $(date -u +%s) - BACKUP_KEEP_DAYS * 86400 ))" +%Y%m%d%H%M%S)
remaining=$(ls -1 "$BACKUP_DIR" | grep -c '^phr-[0-9TZ]*\.tar\(\.enc\)\?$' || true)
for f in $(ls -1 "$BACKUP_DIR" | grep '^phr-[0-9TZ]*\.tar\(\.enc\)\?$' | sort); do
    stamp=${f#phr-}; stamp=$(printf '%s' "${stamp%%.*}" | tr -d 'TZ')   # AAAAMMDDHHMMSS (comparación numérica, portable)
    if [ "$stamp" -lt "$CUTOFF" ] && [ "$remaining" -gt "$BACKUP_KEEP_MIN" ]; then
        rm -f "$BACKUP_DIR/$f" "$BACKUP_DIR/$f.sha256"
        remaining=$((remaining - 1))
        log "Retención: eliminada $f"
    fi
done

SUCCESS=true
write_status true "$FINAL_NAME" "$BYTES" "$remaining"
log "Copia creada: $BACKUP_DIR/$FINAL_NAME ($BYTES bytes). Copias conservadas: $remaining."
log "RECUERDA: una copia solo en este servidor no protege contra pérdida del equipo. Cópiala a otro lugar."
