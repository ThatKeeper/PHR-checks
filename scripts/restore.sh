#!/bin/sh
# Restaura una copia (base de datos + documentos). DESTRUCTIVO: reemplaza lo que haya.
#
#   docker compose stop app caddy
#   docker compose --profile tools run --rm restore /backups/phr-AAAAMMDDTHHMMSSZ.tar.enc
#   docker compose up -d
#
# Qué hace: verifica la copia -> (copia de seguridad previa de lo actual) -> reemplaza la base en UNA transacción
# (si falla, la base actual queda intacta) -> reemplaza `clients/` de los documentos -> comprueba que cada documento
# de la base existe y coincide con su SHA-256.
set -eu
umask 077
SCRIPT_NAME=restore
. "$(dirname "$0")/backup_lib.sh"

FILE=""; ASSUME_YES=false; SAFETY=true; FORCE=false
for arg in "$@"; do
    case "$arg" in
        --yes) ASSUME_YES=true ;;
        --skip-safety-backup) SAFETY=false ;;
        --force) FORCE=true ;;
        -*) die "Opción desconocida: $arg" ;;
        *) FILE="$arg" ;;
    esac
done
[ -n "$FILE" ] || die "Uso: restore.sh <archivo de copia> [--yes] [--skip-safety-backup] [--force]"
[ -f "$FILE" ] || die "No existe el archivo: $FILE"
case "$STORAGE_ROOT" in /|"") die "STORAGE_ROOT no es válido." ;; esac
[ -d "$STORAGE_ROOT" ] && [ -w "$STORAGE_ROOT" ] || die "STORAGE_ROOT ($STORAGE_ROOT) no existe o no es escribible (¿montado en solo lectura?)."
load_passphrase

if [ -f "$FILE.sha256" ]; then
    (cd "$(dirname "$FILE")" && sha256sum -c "$(basename "$FILE").sha256" >/dev/null 2>&1) || die "El archivo no coincide con su .sha256 (dañado en tránsito o alterado)."
    log "Suma SHA-256 del archivo correcta."
fi

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
log "Verificando la copia…"
extract_bundle "$FILE" "$TMP"
log "Conteos al momento de la copia:"; sed 's/^/    /' "$TMP/row_counts.txt"

# La aplicación debe estar detenida: conexiones activas ≠ 0 => abortar (salvo --force).
others=$(psql -X -At -c "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()" || echo 0)
if [ "$others" != "0" ] && [ "$FORCE" != "true" ]; then
    die "Hay $others conexión(es) activa(s) a la base. Detén la aplicación primero (docker compose stop app) o usa --force."
fi

if [ "$ASSUME_YES" != "true" ]; then
    printf 'Esto REEMPLAZARÁ la base de datos "%s" y los documentos de %s.\nEscribe RESTAURAR para continuar: ' "$PGDATABASE" "$STORAGE_ROOT"
    read -r answer
    [ "$answer" = "RESTAURAR" ] || die "Cancelado."
fi

if [ "$SAFETY" = "true" ]; then
    log "Copia de seguridad previa de lo que existe ahora (se omite con --skip-safety-backup)…"
    BACKUP_DIR="${BACKUP_DIR}" sh "$(dirname "$0")/backup.sh" || die "No se pudo hacer la copia previa. No se restauró nada. (Si la base actual está inservible: --skip-safety-backup)"
fi

log "Restaurando la base de datos en una sola transacción…"
pg_restore --no-owner --no-privileges --exit-on-error -f "$TMP/restore.sql" "$TMP/db.dump"
{
    echo "BEGIN;"
    echo "DROP SCHEMA public CASCADE;"
    echo "CREATE SCHEMA public;"
    cat "$TMP/restore.sql"
    echo "COMMIT;"
} | psql -X -q -v ON_ERROR_STOP=1 >/dev/null
log "Base de datos restaurada."

log "Restaurando documentos…"
rm -rf "$STORAGE_ROOT/.restore-tmp"
mkdir -p "$STORAGE_ROOT/.restore-tmp"
tar -xzf "$TMP/storage.tar.gz" -C "$STORAGE_ROOT/.restore-tmp"
rm -rf "$STORAGE_ROOT/clients"
if [ -d "$STORAGE_ROOT/.restore-tmp/clients" ]; then mv "$STORAGE_ROOT/.restore-tmp/clients" "$STORAGE_ROOT/clients"; else mkdir -p "$STORAGE_ROOT/clients"; fi
rm -rf "$STORAGE_ROOT/.restore-tmp"
# El usuario de la aplicación (uid 10001 en el Dockerfile) debe poder leer y escribir.
chown -R "${RESTORE_CHOWN:-10001:10001}" "$STORAGE_ROOT/clients" 2>/dev/null || log "AVISO: no se pudo cambiar el propietario de los documentos (RESTORE_CHOWN)."

log "Conteos actuales tras restaurar:"
for t in $COUNT_TABLES; do printf '    %s %s\n' "$t" "$(psql -X -At -c "SELECT count(*) FROM $t" 2>/dev/null || echo null)"; done
if check_storage_integrity "$STORAGE_ROOT"; then
    log "RESTAURACIÓN COMPLETA Y VERIFICADA. Ya puedes iniciar la aplicación: docker compose up -d"
else
    log "RESTAURACIÓN TERMINADA CON ADVERTENCIAS: hay documentos faltantes o alterados (ver arriba)." >&2
    exit 3
fi
