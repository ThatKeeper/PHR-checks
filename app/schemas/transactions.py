import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, computed_field

from app.schemas.common import In, Money, NonNegMoney, Out, Rate, Warning_

Treatment = Literal["rate", "exempt", "manual"]
TxType = Literal["sale", "purchase", "expense"]


class TransactionIn(In):
    type: TxType
    transaction_date: date
    ncf: str | None = Field(None, max_length=30)
    third_party_name: str = Field(min_length=1, max_length=200)
    third_party_rnc: str | None = Field(None, max_length=30)
    taxable_amount: Money
    itbis_treatment: Treatment = "rate"
    itbis_rate: Rate | None = None  # solo con tratamiento "rate"; si falta se usa la tasa predeterminada
    itbis_amount: Money | None = None  # solo con tratamiento "manual"
    exempt_amount: NonNegMoney = Decimal("0.00")
    withheld_amount: NonNegMoney = Decimal("0.00")
    notes: str | None = Field(None, max_length=2000)


class TransactionUpdate(In):
    transaction_date: date | None = None
    ncf: str | None = Field(None, max_length=30)
    third_party_name: str | None = Field(None, min_length=1, max_length=200)
    third_party_rnc: str | None = Field(None, max_length=30)
    taxable_amount: Money | None = None
    itbis_treatment: Treatment | None = None
    itbis_rate: Rate | None = None
    itbis_amount: Money | None = None
    exempt_amount: NonNegMoney | None = None
    withheld_amount: NonNegMoney | None = None
    notes: str | None = Field(None, max_length=2000)


class TransactionOut(Out):
    id: uuid.UUID
    type: str
    transaction_date: date
    ncf: str | None
    third_party_name: str
    third_party_rnc: str | None
    taxable_amount: Decimal
    itbis_rate: Decimal | None
    itbis_amount: Decimal
    exempt_amount: Decimal
    withheld_amount: Decimal
    total_amount: Decimal
    notes: str | None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def itbis_treatment(self) -> str:
        if self.itbis_rate is not None:
            return "rate"
        return "manual" if self.itbis_amount != 0 else "exempt"


class TransactionTotals(Out):
    count: int
    taxable_amount: Decimal
    exempt_amount: Decimal
    itbis_amount: Decimal
    withheld_amount: Decimal
    total_amount: Decimal


class TransactionList(Out):
    items: list[TransactionOut]
    total: int
    totals: TransactionTotals


class TransactionSaved(Out):
    item: TransactionOut
    warnings: list[Warning_] = []
