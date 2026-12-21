import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(max_digits=14, decimal_places=2)]
NonNegMoney = Annotated[Decimal, Field(max_digits=14, decimal_places=2, ge=0)]
PositiveMoney = Annotated[Decimal, Field(max_digits=14, decimal_places=2, gt=0)]
Quantity = Annotated[Decimal, Field(max_digits=14, decimal_places=3, ge=0)]
Rate = Annotated[Decimal, Field(max_digits=5, decimal_places=2, ge=0, le=100)]


def trim_cost(value: Decimal) -> str:
    """Costo unitario: al menos 2 decimales y hasta 6 si hacen falta (12.50, 0.035)."""
    text = f"{Decimal(value):.6f}".rstrip("0")
    head, _, tail = text.partition(".")
    return f"{head}.{tail.ljust(2, '0')}"


class In(BaseModel):
    """Base de las entradas: recorta espacios y rechaza campos desconocidos."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Warning_(BaseModel):
    code: str
    message: str
    existing_id: uuid.UUID | None = None


__all__ = ["Money", "NonNegMoney", "PositiveMoney", "Quantity", "Rate", "In", "Out", "Warning_", "trim_cost", "date", "datetime"]
