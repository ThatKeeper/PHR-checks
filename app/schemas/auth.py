import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    last_login_at: datetime | None = None
    full_name: str | None = None
    role: str = "owner"        # owner | admin | member | readonly | custom
    role_name: str = ""
    can_approve: bool = True
    permissions: list[str] = []
    view_only: bool = False    # no puede cambiar nada en ningún cliente
    avatar_version: int | None = None   # None = sin foto; si no, va en la dirección para que el navegador pida la nueva


class ProfileIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(min_length=1, max_length=150)


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=150)
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)   # la longitud mínima la valida el servicio (mensaje claro)


class RegistrationToken(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class RegistrationDecision(RegistrationToken):
    approve: bool


class RegistrationSettingsIn(BaseModel):
    enabled: bool
    approver_email: str | None = Field(default=None, max_length=320)


class SessionOut(BaseModel):
    id: uuid.UUID
    device_label: str | None
    ip_address: str | None
    created_at: datetime
    last_seen_at: datetime
    is_current: bool


class LoginResponse(BaseModel):
    user: UserOut
    csrf_token: str


class MeResponse(BaseModel):
    user: UserOut
    csrf_token: str
    session: SessionOut


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)  # la longitud mínima la valida el servicio (mensaje claro)


class ChangePasswordResponse(BaseModel):
    revoked_other_sessions: int


class ApproverIn(BaseModel):
    can_approve: bool


class RoleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(max_length=40)


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field("member", max_length=40)   # rol predeterminado o id de uno personalizado


class ClientAccessIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clients: dict[uuid.UUID, Literal["none", "read", "write"]] = Field(default_factory=dict, max_length=5000)
