#!/usr/bin/env python3
"""Revisión previa al despliegue de producción: valida el archivo .env SIN arrancar nada y sin dependencias.

    python scripts/preflight.py            # revisa ./.env
    python scripts/preflight.py ruta/.env

Sale con código 1 si hay ERRORES (no desplegar). Los AVISOS no bloquean pero conviene atenderlos.
"""
from __future__ import annotations

import os
import re
import stat
import sys
from pathlib import Path

PLACEHOLDER = re.compile(r"CAMBIAR|changeme|example|ejemplo|password|secret|tu_?clave", re.I)
HOSTNAME = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", re.I)


def parse_env(text: str) -> dict[str, str]:
    env: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        env[key.strip()] = value.strip().strip('"').strip("'")
    return env


def check(env: dict[str, str]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    err = lambda m: out.append(("ERROR", m))  # noqa: E731
    warn = lambda m: out.append(("AVISO", m))  # noqa: E731
    ok = lambda m: out.append(("OK", m))  # noqa: E731

    if env.get("APP_ENV") != "production":
        err("APP_ENV debe ser 'production'.")
    else:
        ok("APP_ENV=production")

    secret = env.get("APP_SECRET_KEY", "")
    if len(secret) < 32 or PLACEHOLDER.search(secret) or len(set(secret)) < 12:
        err("APP_SECRET_KEY es corta, de ejemplo o de poca variedad (mín. 32 caracteres aleatorios).")
    else:
        ok("APP_SECRET_KEY con longitud y variedad suficientes")

    pg = env.get("POSTGRES_PASSWORD", "")
    if len(pg) < 16 or PLACEHOLDER.search(pg):
        err("POSTGRES_PASSWORD es corta (mín. 16) o de ejemplo. Usa solo letras y números para no romper la URL.")
    elif not re.fullmatch(r"[A-Za-z0-9]+", pg):
        err("POSTGRES_PASSWORD debe tener solo letras y números (si no, rompe DATABASE_URL).")
    else:
        ok("POSTGRES_PASSWORD válida")

    if env.get("SESSION_COOKIE_SECURE", "").lower() != "true":
        err("SESSION_COOKIE_SECURE debe ser true (cookies solo por HTTPS).")
    else:
        ok("SESSION_COOKIE_SECURE=true")

    domain = env.get("APP_DOMAIN", "")
    if not HOSTNAME.match(domain) or domain.lower().endswith((".local", ".localhost", ".test", ".example")):
        err("APP_DOMAIN debe ser un dominio público real (p. ej. contabilidad.tudominio.com).")
    else:
        ok(f"APP_DOMAIN={domain}")
        origins = [o.strip() for o in env.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
        if origins != [f"https://{domain}"]:
            err(f"ALLOWED_ORIGINS debe ser exactamente https://{domain} (hoy: {env.get('ALLOWED_ORIGINS') or 'vacío'}).")
        else:
            ok("ALLOWED_ORIGINS coincide con el dominio y usa https")

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", env.get("ACME_EMAIL", "")):
        warn("ACME_EMAIL vacío o inválido: Let's Encrypt lo usa para avisos de expiración.")
    if env.get("CADDYFILE") != "./deploy/Caddyfile.prod":
        err("CADDYFILE debe ser ./deploy/Caddyfile.prod (el Caddyfile de desarrollo no usa HTTPS).")
    else:
        ok("CADDYFILE=./deploy/Caddyfile.prod")

    phrase = env.get("BACKUP_PASSPHRASE", "")
    if len(phrase) < 20 or PLACEHOLDER.search(phrase):
        err("BACKUP_PASSPHRASE es corta (mín. 20) o de ejemplo: las copias saldrían con cifrado débil.")
    else:
        ok("BACKUP_PASSPHRASE definida (recuerda guardarla FUERA del servidor)")

    try:
        if int(env.get("MAX_REQUEST_SIZE", "36700160")) < int(env.get("MAX_UPLOAD_SIZE", "31457280")):
            err("MAX_REQUEST_SIZE no puede ser menor que MAX_UPLOAD_SIZE.")
    except ValueError:
        err("MAX_REQUEST_SIZE / MAX_UPLOAD_SIZE deben ser números.")
    if env.get("RATE_LIMIT_ENABLED", "true").lower() == "false":
        err("RATE_LIMIT_ENABLED=false no debe usarse en producción.")
    if env.get("LOG_LEVEL", "INFO").upper() == "DEBUG":
        warn("LOG_LEVEL=DEBUG en producción puede registrar datos sensibles.")
    return out


def main(argv: list[str]) -> int:
    path = Path(argv[1] if len(argv) > 1 else ".env")
    if not path.is_file():
        print(f"ERROR: no existe {path}. Copia .env.example a .env y complétalo.")
        return 1
    results = check(parse_env(path.read_text(encoding="utf-8")))
    if os.name == "posix" and path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        results.append(("AVISO", f"{path} es legible por otros usuarios del servidor: chmod 600 {path}"))
    for level, message in results:
        print(f"[{level:<5}] {message}")
    errors = sum(1 for level, _ in results if level == "ERROR")
    print(f"\n{errors} error(es), {sum(1 for l, _ in results if l == 'AVISO')} aviso(s).")
    print("Listo para desplegar." if not errors else "NO despliegues hasta corregir los errores.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
