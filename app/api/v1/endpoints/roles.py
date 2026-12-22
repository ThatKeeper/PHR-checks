"""Roles y permisos de la oficina. Solo el desarrollador los crea, cambia o borra."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, actor_from, require_auth
from app.api.helpers import jsonify
from app.core.database import get_db
from app.core.permissions import OWNER_NAME, PERMISSIONS, USERS_MANAGE
from app.schemas.common import In
from app.services import roles as svc

router = APIRouter(prefix="/roles", tags=["roles"])
Level = Literal["none", "read", "write"]


class RoleData(In):
    name: str | None = Field(None, max_length=60)          # se ignora en los roles predeterminados
    description: str | None = Field(None, max_length=300)
    permissions: list[str] = Field(default_factory=list, max_length=50)
    client_access: Level = "none"
    clients: dict[uuid.UUID, Level] = Field(default_factory=dict, max_length=5000)


@router.get("")
def list_roles(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    if not auth.may_approve:
        auth.access.require(USERS_MANAGE)
    out = {"items": svc.list_roles(db, auth.access), "owner_name": OWNER_NAME, "can_edit": auth.access.is_owner}
    if auth.access.is_owner:
        out["permissions"] = [{"key": key, "label": label, "help": text} for key, label, text in PERMISSIONS]
        out["clients"] = svc.client_choices(db)
    return jsonify(out)


@router.post("", status_code=201)
def create_role(payload: RoleData, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return svc.save_role(db, auth.access, actor_from(request, auth), None, payload.model_dump())


@router.put("/{key}")
def save_role(key: str, payload: RoleData, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    return svc.save_role(db, auth.access, actor_from(request, auth), key, payload.model_dump())


@router.delete("/{key}", status_code=204)
def delete_role(key: str, request: Request, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)):
    svc.delete_role(db, auth.access, actor_from(request, auth), key)
    return Response(status_code=204)
