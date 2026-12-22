import uuid
from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import In


class DocumentUpdate(In):
    original_filename: str | None = Field(None, min_length=1, max_length=255)
    category_id: uuid.UUID | None = None
    document_date: date | None = None
    notes: str | None = Field(None, max_length=2000)


Read = Annotated[str, Field(max_length=300)]


class ScanFields(In):
    """Datos leídos por el escáner, como texto: un dato mal leído no debe impedir guardar la foto."""

    name: Read | None = None
    rnc: Read | None = None
    ncf: Read | None = None
    date: Read | None = None
    modified_ncf: Read | None = None
    subtotal: Read | None = None
    exempt: Read | None = None
    itbis: Read | None = None
    tip: Read | None = None
    other_taxes: Read | None = None
    itbis_withheld: Read | None = None
    isr_withheld: Read | None = None
    total: Read | None = None


class ScanItem(In):
    description: Read = ""
    quantity: Read = ""
    unit_price: Read = ""


class ScanData(In):
    fields: ScanFields
    items: list[ScanItem] = Field(default_factory=list, max_length=300)
    text: str = Field("", max_length=100_000)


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
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: str = Field(min_length=1, max_length=80)
    keywords: list[Annotated[str, Field(max_length=60)]] = Field(default_factory=list, max_length=50)
    extensions: list[Annotated[str, Field(max_length=10)]] = Field(default_factory=list, max_length=30)
