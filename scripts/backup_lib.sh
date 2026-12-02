#!/bin/sh
# Funciones comunes de copia y restauración. Se usa con `. /scripts/backup_lib.sh` (POSIX sh / busybox ash).
# No ejecutar directamente.

log() { printf '%s [%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${SCRIPT_NAME:-backup}" "$*"; }
die() { log "ERROR: $*" >&2; exit 1; }

: "${PGDATABASE:?Define PGHOST, PGUSER, PGPASSWORD y PGDATABASE}"
: "${BACKUP_DIR:=/backups}"
: "${STORAGE_ROOT:=/srv/storage}"
: "${STATUS_DIR:=}"
: "${BACKUP_KEEP_DAYS:=14}"
: "${BACKUP_KEEP_MIN:=3}"
: "${BACKUP_PBKDF2_ITER:=600000}"
# Tablas cuyo conteo se guarda en la copia (informativo: permite comparar tras restaurar).
COUNT_TABLES="clients transactions inventory_items fixed_assets liabilities equity_entries cash_movements quotations documents audit_logs"

# La frase de paso puede venir de BACKUP_PASSPHRASE o de un archivo (BACKUP_PASSPHRASE_FILE).
load_passphrase() {
    if [ -z "${BACKUP_PASSPHRASE:-}" ] && [ -n "${BACKUP_PASSPHRASE_FILE:-}" ]; then
        [ -r "$BACKUP_PASSPHRASE_FILE" ] || die "No se puede leer BACKUP_PASSPHRASE_FILE."
        BACKUP_PASSPHRASE=$(cat "$BACKUP_PASSPHRASE_FILE")
    fi
    export BACKUP_PASSPHRASE
}

is_encrypted() { case "$1" in *.enc) return 0 ;; *) return 1 ;; esac; }

# encrypt <entrada> <salida>   /   decrypt_to_stdout <archivo>
encrypt_file() {
    openssl enc -aes-256-cbc -pbkdf2 -iter "$BACKUP_PBKDF2_ITER" -salt -pass env:BACKUP_PASSPHRASE -in "$1" -out "$2"
}
decrypt_to_stdout() {
    if is_encrypted "$1"; then
        [ -n "${BACKUP_PASSPHRASE:-}" ] || die "La copia está cifrada: define BACKUP_PASSPHRASE."
        openssl enc -d -aes-256-cbc -pbkdf2 -iter "$BACKUP_PBKDF2_ITER" -salt -pass env:BACKUP_PASSPHRASE -in "$1"
    else
        cat "$1"
    fi
}

# extract_bundle <archivo> <destino>: descifra, extrae y VERIFICA las sumas SHA-256 internas.
extract_bundle() {
    mkdir -p "$2"
    decrypt_to_stdout "$1" | tar -xf - -C "$2" || die "No se pudo descifrar/extraer la copia (¿frase de paso incorrecta o archivo dañado?)."
    for f in db.dump storage.tar.gz row_counts.txt manifest.json SHA256SUMS; do
        [ -f "$2/$f" ] || die "La copia está incompleta: falta $f."
    done
    (cd "$2" && sha256sum -c SHA256SUMS >/dev/null 2>&1) || die "La verificación SHA-256 interna FALLÓ: la copia está dañada o fue alterada."
    log "Copia descifrada y verificada (SHA-256 correcto)."
}

# check_storage_integrity <raíz de archivos>: cada documento de la BD debe existir y coincidir con su SHA-256.
# Devuelve 0 si todo está bien; imprime un resumen. Usa PGDATABASE (o la base indicada en $1_DB).
check_storage_integrity() {
    root="$1"; db="${2:-$PGDATABASE}"
    total=0; missing=0; bad=0
    listing=$(psql -X -At -F '|' -d "$db" -c "SELECT storage_key, sha256 FROM documents ORDER BY storage_key") || return 2
    if [ -n "$listing" ]; then
        OLDIFS=$IFS
        IFS='
'
        for line in $listing; do
            IFS=$OLDIFS
            key=${line%%|*}; want=${line#*|}
            total=$((total + 1))
            case "$key" in /*|*..*) log "Clave de almacenamiento sospechosa: $key"; bad=$((bad + 1)); continue ;; esac
            if [ ! -f "$root/$key" ]; then
                missing=$((missing + 1)); log "FALTA el archivo del documento: $key"
            else
                got=$(sha256sum "$root/$key" | cut -d' ' -f1)
                [ "$got" = "$want" ] || { bad=$((bad + 1)); log "SHA-256 DISTINTO: $key"; }
            fi
            IFS='
'
        done
        IFS=$OLDIFS
    fi
    log "Integridad de documentos: $total en la base, $missing faltantes, $bad con SHA-256 distinto."
    [ "$missing" -eq 0 ] && [ "$bad" -eq 0 ]
}

# (el estado no contiene secretos y debe ser legible por el usuario de la aplicación: 644, aunque umask sea 077)
# write_status <ok:true|false> [archivo] [bytes] [kept]: deja last_backup.json para la pantalla de Configuración.
write_status() {
    [ -n "$STATUS_DIR" ] && [ -d "$STATUS_DIR" ] || return 0
    ok="$1"; file="${2:-}"; bytes="${3:-0}"; kept="${4:-0}"
    enc=false; is_encrypted "$file" && enc=true
    tmp="$STATUS_DIR/.last_backup.json.tmp"
    printf '{"ok": %s, "finished_at": "%s", "file": "%s", "size_bytes": %s, "encrypted": %s, "kept": %s}\n' \
        "$ok" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$file" "$bytes" "$enc" "$kept" > "$tmp" && chmod 644 "$tmp" && mv "$tmp" "$STATUS_DIR/last_backup.json"
}
