#!/usr/bin/env bash
# PHR Consultas - instalar y usar en Linux o macOS con UN solo comando (requiere Docker).
#
#   ./phr.sh               Instala la primera vez; después arranca y muestra la dirección (lo más común)
#   ./phr.sh instalar      Instala o repara (conserva claves, base de datos y documentos)
#   ./phr.sh iniciar | detener | reiniciar | estado | logs
#   ./phr.sh actualizar    Tras copiar una versión nueva: reconstruye y reinicia (los datos se conservan)
#   ./phr.sh respaldo | verificar
#   ./phr.sh clave         Restablece la contraseña del administrador
#
# Modo de conexión (solo al instalar): PHR_MODO=http (por defecto, lo más simple) o PHR_MODO=https
#   PHR_MODO=https ./phr.sh instalar
set -euo pipefail
cd "$(dirname "$0")"

c_ok=$'\e[32m'; c_warn=$'\e[33m'; c_err=$'\e[31m'; c_info=$'\e[36m'; c_b=$'\e[1m'; c_0=$'\e[0m'
[ -t 1 ] || { c_ok=; c_warn=; c_err=; c_info=; c_b=; c_0=; }
ok()   { printf '  %s✔%s %s\n' "$c_ok" "$c_0" "$*"; }
warn() { printf '  %s!%s %s\n' "$c_warn" "$c_0" "$*"; }
die()  { printf '  %s✖ %s%s\n' "$c_err" "$*" "$c_0" >&2; exit 1; }
step() { printf '\n%s==>%s %s%s%s\n' "$c_info" "$c_0" "$c_b" "$*" "$c_0"; }

env_get() { [ -f .env ] && sed -n "s/^$1=//p" .env | tail -n1 || true; }
mode() { [ "$(env_get PHR_MODE)" = "https" ] && echo https || echo http; }
compose() { docker compose -f compose.yaml -f "compose.lan-$(mode).yaml" "$@"; }
q() { compose "$@" </dev/null; }   # sin leer el teclado (si no, docker se "come" lo que se escriba después)
rand() { (set +o pipefail; LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"); }
port_free() { ! (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

need_docker() {
  command -v docker >/dev/null || die "Docker no está instalado. Instálalo desde https://docs.docker.com/get-docker/ y repite."
  docker compose version >/dev/null 2>&1 || die "Falta Docker Compose v2 (el comando 'docker compose')."
  docker info >/dev/null 2>&1 || die "Docker no está en marcha (o tu usuario no tiene permiso). Inícialo y repite."
}

lan_ip() {
  local ip=""
  if command -v ip >/dev/null; then ip=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n1); fi
  [ -z "$ip" ] && command -v ipconfig >/dev/null && ip=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)
  [ -z "$ip" ] && ip=$(hostname -I 2>/dev/null | awk '{print $1}')
  echo "${ip:-127.0.0.1}"
}

wait_healthy() {
  local limit=$(( $(date +%s) + ${1:-300} )) cid st
  while [ "$(date +%s)" -lt "$limit" ]; do
    cid=$(compose ps -q app 2>/dev/null | head -n1)
    if [ -n "$cid" ]; then
      st=$(docker inspect -f '{{.State.Health.Status}}' "$cid" 2>/dev/null || true)
      [ "$st" = healthy ] && { printf '\n'; return 0; }
    fi
    printf '.'; sleep 3
  done
  printf '\n'; return 1
}

show_urls() {
  local url; url=$(env_get LAN_PRIMARY_URL)
  printf '\n  %sPHR Consultas está listo%s\n' "$c_ok$c_b" "$c_0"
  printf '  En este equipo:        %s\n' "$(echo "$url" | sed "s#//[0-9.]*#//localhost#")"
  printf '  Desde celular u otro PC: %s%s%s  (misma red wifi)\n' "$c_b" "$url" "$c_0"
  if [ "$(mode)" = https ]; then
    local hp; hp=$(env_get HTTP_PORT); [ "$hp" = 80 ] && hp="" || hp=":$hp"
    printf '  Certificado para celulares: http://%s%s/certificado\n' "$(env_get LAN_PRIMARY_IP)" "$hp"
  fi
}

open_browser() {
  local url; url=$(env_get LAN_PRIMARY_URL)
  if command -v xdg-open >/dev/null; then xdg-open "$url" >/dev/null 2>&1 || true
  elif command -v open >/dev/null; then open "$url" || true; fi
}

write_env() {
  local m=$1 http https ip secret pg backup secure origins scheme port suffix hosts
  secret=$(env_get APP_SECRET_KEY); [ ${#secret} -ge 32 ] && [[ "$secret" != *CAMBIAR* ]] || secret=$(rand 64)
  pg=$(env_get POSTGRES_PASSWORD); [[ "$pg" =~ ^[A-Za-z0-9]{16,}$ ]] || pg=$(rand 28)
  backup=$(env_get BACKUP_PASSPHRASE); NEW_BACKUP_KEY=0
  if [ ${#backup} -lt 20 ] || [[ "$backup" == *CAMBIAR* ]]; then backup=$(rand 32); NEW_BACKUP_KEY=1; fi

  http=$(env_get HTTP_PORT); https=$(env_get HTTPS_PORT)
  if [ -z "$http" ]; then
    for pair in "80 443" "8080 8443" "8081 8444"; do
      set -- $pair
      if port_free "$1" && { [ "$m" = http ] || port_free "$2"; }; then http=$1; https=$2; break; fi
    done
    [ -n "$http" ] || die "Los puertos 80/443, 8080/8443 y 8081/8444 están ocupados. Libera alguno y repite."
  fi
  https=${https:-443}

  ip=$(lan_ip)
  scheme=$m; [ "$m" = https ] && port=$https || port=$http
  suffix=""; { [ "$m" = https ] && [ "$port" = 443 ]; } || { [ "$m" = http ] && [ "$port" = 80 ]; } || suffix=":$port"
  origins="$scheme://$ip$suffix,$scheme://localhost$suffix,$scheme://127.0.0.1$suffix"
  hosts="https://$ip https://localhost https://127.0.0.1"
  secure=false; [ "$m" = https ] && secure=true

  umask 077
  cat > .env <<EOF
# Generado por phr.sh ($(date '+%Y-%m-%d %H:%M')). NO lo compartas: contiene las claves.
# Si lo pierdes, la base de datos existente deja de ser accesible. Guárdalo junto con las copias de seguridad.
APP_ENV=production
LAN_MODE=true
PHR_MODE=$m
APP_SECRET_KEY=$secret
DATABASE_URL=postgresql+psycopg://phr:$pg@db:5432/phr_contable
STORAGE_ROOT=./storage
SESSION_COOKIE_SECURE=$secure
ALLOWED_ORIGINS=$origins

MAX_UPLOAD_SIZE=31457280
MAX_SCAN_PAGES=20
MAX_REQUEST_SIZE=36700160
SESSION_IDLE_MINUTES=180
SESSION_MAX_DAYS=30
LOGIN_MAX_FAILURES=5
LOGIN_LOCKOUT_MINUTES=15
RATE_LIMIT_ENABLED=true
RATE_LIMIT_API_PER_MIN=600
RATE_LIMIT_UPLOAD_PER_MIN=30
RATE_LIMIT_EXPORT_PER_MIN=60
LOG_LEVEL=INFO

POSTGRES_USER=phr
POSTGRES_PASSWORD=$pg
POSTGRES_DB=phr_contable

# Red local
HTTP_PORT=$http
HTTPS_PORT=$https
LAN_HOSTS=$hosts
LAN_PRIMARY_URL=$scheme://$ip$suffix
LAN_PRIMARY_IP=$ip

# Copias de seguridad
BACKUP_PASSPHRASE=$backup
BACKUP_KEEP_DAYS=14
BACKUP_KEEP_MIN=3
BACKUP_STALE_HOURS=36
EOF
  umask 022
}

create_admin() {
  local email p1 p2
  printf '\n  %sCuenta del administrador%s (con ella entrarás a la aplicación)\n' "$c_b" "$c_0"
  while :; do
    read -rp "  Correo: " email || die "Entrada cerrada: no se creó el administrador. Créalo con ./phr.sh clave"
    [[ "$email" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || { warn "Ese correo no parece válido."; continue; }
    read -rsp "  Contraseña (mínimo 12 caracteres): " p1 || die "Entrada cerrada."; echo
    read -rsp "  Repite la contraseña: " p2 || die "Entrada cerrada."; echo
    [ "$p1" = "$p2" ] || { warn "No coinciden."; continue; }
    [ ${#p1} -ge 12 ] || { warn "Debe tener al menos 12 caracteres."; continue; }
    break
  done
  if printf '%s\n' "$p1" | compose exec -T app python -m scripts.create_admin --email "$email" --password-stdin; then ok "Administrador creado: $email"
  else warn "No se creó (¿ya existía?). Para cambiar la contraseña: ./phr.sh clave"; fi
}

cmd_instalar() {
  local m=${PHR_MODO:-}
  [ -z "$m" ] && [ -f .env ] && m=$(mode)
  m=${m:-http}
  [[ "$m" =~ ^https?$ ]] || die "PHR_MODO debe ser http o https."
  printf '%s=====================================================%s\n' "$c_info" "$c_0"
  printf '%s   PHR Consultas - instalación (%s)%s\n' "$c_info$c_b" "$(echo "$m" | tr a-z A-Z)" "$c_0"
  printf '%s=====================================================%s\n' "$c_info" "$c_0"
  step "1/4  Comprobando Docker"; need_docker; ok "Docker $(docker version -f '{{.Server.Version}}' 2>/dev/null)"
  step "2/4  Configuración y claves"; write_env "$m"; ok ".env listo (claves aleatorias; permisos solo para tu usuario)"
  mkdir -p backups logs
  step "3/4  Construyendo e iniciando (la primera vez tarda unos minutos)"
  q up -d --build || die "No se pudo construir o arrancar. Mira: ./phr.sh logs"
  printf '  Esperando a que la aplicación responda'
  wait_healthy 360 || die "La aplicación no respondió a tiempo. Mira: ./phr.sh logs"
  ok "Aplicación y base de datos en marcha (migraciones aplicadas)"
  step "4/4  Administrador"
  local n; n=$(q exec -T db psql -U phr -d phr_contable -tAc "select count(*) from admin_users" 2>/dev/null | tr -d '[:space:]' || echo 0)
  if [ "${n:-0}" != "0" ]; then ok "Ya existe un administrador (se conserva)"; else create_admin; fi
  if [ "${NEW_BACKUP_KEY:-0}" = 1 ] || [ ! -f .install-clave-mostrada ]; then
    warn "Clave de las copias de seguridad (guárdala FUERA de este equipo; sin ella no se pueden restaurar):"
    printf '      %s%s%s\n' "$c_b" "$(env_get BACKUP_PASSPHRASE)" "$c_0"
    : > .install-clave-mostrada
  fi
  if [ "$m" = https ]; then
    mkdir -p certificado
    q cp caddy:/data/caddy/pki/authorities/local/root.crt certificado/PHR-Consultas-CA.crt >/dev/null 2>&1 \
      && ok "Certificado raíz en ./certificado (instálalo en los equipos que vayan a entrar)" || warn "El certificado aún no está listo; repite ./phr.sh instalar en un minuto."
  fi
  show_urls
  printf '\n  Copias diarias (cron):  0 3 * * *  %s/phr.sh respaldo >> %s/logs/respaldo.log 2>&1\n' "$PWD" "$PWD"
}

ensure_running() {
  [ -f .env ] || { cmd_instalar; return; }
  need_docker
  q up -d >/dev/null 2>&1 || q up -d
  printf '  Iniciando'; wait_healthy 240 || die "La aplicación no respondió. Mira: ./phr.sh logs"
}

case "${1:-}" in
  "")          if [ -f .env ]; then ensure_running; show_urls; open_browser; else cmd_instalar; open_browser; fi ;;
  instalar)    cmd_instalar ;;
  iniciar|abrir) ensure_running; show_urls; [ "${1}" = abrir ] && open_browser ;;
  detener)     need_docker; compose stop; ok "Detenido. Los datos se conservan." ;;
  reiniciar)   need_docker; compose restart; wait_healthy 240 && show_urls ;;
  estado)      need_docker; compose ps; show_urls ;;
  logs)        need_docker; compose logs --tail=100 -f app caddy ;;
  actualizar)  need_docker; step "Reconstruyendo con la versión nueva (los datos se conservan)"
               q up -d --build --remove-orphans; printf '  Esperando'; wait_healthy 360 || die "No respondió. Mira: ./phr.sh logs"
               docker image prune -f >/dev/null 2>&1 || true; ok "Actualizado a la versión $(sed -n 's/__version__ = "\(.*\)"/\1/p' app/__init__.py)"; show_urls ;;
  respaldo)    ensure_running; compose --profile tools run --rm -T backup; ok "Copias en: $PWD/backups" ;;
  verificar)   ensure_running; compose --profile tools run --rm -T verify ;;
  clave)       ensure_running; read -rp "  Correo del administrador: " e; compose exec app python -m scripts.create_admin --email "$e" --reset-password ;;
  *)           sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
