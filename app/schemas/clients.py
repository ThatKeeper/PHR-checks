import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import In, Out


class ClientIn(In):
    legal_name: str = Field(min_length=1, max_length=200)
    rnc: str = Field(min_length=1, max_length=30)
    tax_regime: str = Field(min_length=1, max_length=50)
    phone: str = Field(min_length=1, max_length=30)
    email: str | None = Field(None, max_length=320)
    address: str | None = Field(None, max_length=500)


class ClientUpdate(In):
    legal_name: str | None = Field(None, min_length=1, max_length=200)
    rnc: str | None = Field(None, min_length=1, max_length=30)
    tax_regime: str | None = Field(None, min_length=1, max_length=50)
    phone: str | None = Field(None, min_length=1, max_length=30)
    email: str | None = Field(None, max_length=320)
    address: str | None = Field(None, max_length=500)
    is_active: bool | None = None


class ClientOut(Out):
    id: uuid.UUID
    legal_name: str
    rnc: str
    tax_regime: str
    phone: str
    email: str | None
    address: str | None
    is_active: bool
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    access: Literal["read", "write"] = "write"     # lo que puede hacer con él quien pregunta


class ClientList(Out):
    items: list[ClientOut]
    total: int
