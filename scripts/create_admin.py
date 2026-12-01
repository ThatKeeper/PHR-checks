"""Crea el administrador (o restablece su contraseña).

Uso:
    python -m scripts.create_admin --email admin@ejemplo.com
    python -m scripts.create_admin --email admin@ejemplo.com --reset-password
"""
import argparse
import getpass
import sys

from app.core.database import SessionLocal
from app.services import auth as auth_service


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gestión del administrador de PHR Contable")
    parser.add_argument("--email", required=True)
    parser.add_argument("--reset-password", action="store_true", help="Cambia la contraseña y cierra todas las sesiones")
    args = parser.parse_args(argv)

    password = getpass.getpass("Contraseña (mínimo 12 caracteres): ")
    if password != getpass.getpass("Repite la contraseña: "):
        print("Las contraseñas no coinciden.", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        try:
            if args.reset_password:
                user = auth_service.reset_password(db, email=args.email, password=password)
                print(f"Contraseña actualizada para {user.email}. Se cerraron todas sus sesiones.")
            else:
                user = auth_service.create_admin(db, email=args.email, password=password)
                print(f"Administrador creado: {user.email}")
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
