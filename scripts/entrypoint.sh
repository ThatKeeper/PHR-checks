#!/bin/sh
set -e
# Un solo worker a propósito: el límite de peticiones (app/core/ratelimit.py) vive en memoria del proceso.
# FORWARDED_ALLOW_IPS: la app solo es alcanzable desde Caddy (red interna), por eso "*" es aceptable por defecto.
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-*}"
