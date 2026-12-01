"""Autorización de acceso a clientes contables.

Hoy hay un único administrador con acceso a todos los clientes. Este es el ÚNICO punto que cambia
cuando existan empleados (tabla `client_user_assignments`, ver BACKEND_SCHEMA §11).
"""
from app.models.admin_user import AdminUser
from app.models.client import Client


def can_access_client(user: AdminUser, client: Client) -> bool:
    return bool(user.is_active)
