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
    role: str = "owner"
    can_approve: bool = True   # el propietario siempre; un miembro solo si el propietario se lo permite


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
    role: Literal["admin", "member", "readonly"]


class ApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["admin", "member", "readonly"] = "member"
