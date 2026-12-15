"""Crea el administrador (o restablece su contraseña).

Uso:
    python -m scripts.create_admin --email admin@ejemplo.com
    python -m scripts.create_admin --email admin@ejemplo.com --reset-password
    printf '%s\n' "$CLAVE" | python -m scripts.create_admin --email admin@ejemplo.com --password-stdin   # sin teclado (instalador)
    python -m scripts.create_admin --email phrconsultas@gmail.com --sole-owner
        Crea (o actualiza) esa cuenta como propietaria con la contraseña indicada y deja a los demás propietarios como
        usuarios normales (conservan su acceso). Es el cambio de cuenta principal de la v1.6.
"""
import argparse
import getpass
import sys

from app.core.database import SessionLocal
from app.services import auth as auth_service


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gestión del administrador de PHR Consultas")
    parser.add_argument("--email", required=True)
    parser.add_argument("--reset-password", action="store_true", help="Cambia la contraseña y cierra todas las sesiones")
    parser.add_argument("--sole-owner", action="store_true",
                        help="Deja esta cuenta como ÚNICA propietaria (la crea si no existe); las demás pasan a usuario normal")
    parser.add_argument("--password-stdin", action="store_true",
                        help="Lee la contraseña de la entrada estándar (una línea) en vez de pedirla por teclado")
    args = parser.parse_args(argv)

    if args.password_stdin:
        password = sys.stdin.readline().rstrip("\r\n")  # la contraseña nunca viaja como argumento (se vería en la lista de procesos)
    else:
        password = getpass.getpass("Contraseña (mínimo 12 caracteres): ")
        if password != getpass.getpass("Repite la contraseña: "):
            print("Las contraseñas no coinciden.", file=sys.stderr)
            return 1

    with SessionLocal() as db:
        try:
            if args.sole_owner:
                from app.services import registration

                auth_service.ensure_owner(db, email=args.email, password=password)
                demoted = registration.make_sole_owner(db, email=args.email)
                print(f"{args.email} es ahora la única cuenta propietaria.")
                for email in demoted:
                    print(f"  {email} pasa a ser usuario normal (conserva su acceso).")
            elif args.reset_password:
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
