import uuid
from datetime import date

from pydantic import BaseModel, Field

from app.schemas.common import In


class DocumentUpdate(In):
    original_filename: str | None = Field(None, min_length=1, max_length=255)
    category_id: uuid.UUID | None = None
    document_date: date | None = None
    notes: str | None = Field(None, max_length=2000)


class LinkTransaction(In):
    transaction_id: uuid.UUID


class CategoryIn(In):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)


class CategoryUpdate(In):
    name: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)
    is_active: bool | None = None


class RuleIn(BaseModel):
    category: str
    keywords: list[str] = []
    extensions: list[str] = []
