import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, computed_field, field_serializer

from app.schemas.common import In, Money, NonNegMoney, Out, Rate, Warning_, trim_cost

Treatment = Literal["rate", "exempt", "manual"]
TxType = Literal["sale", "purchase", "expense"]
Code = Annotated[str | None, Field(pattern=r"^\d{2}$")]
UnitPrice = Annotated[Decimal, Field(max_digits=18, decimal_places=6, ge=0)]
LineQuantity = Annotated[Decimal, Field(max_digits=14, decimal_places=3, gt=0)]


class LineIn(In):
    """Artículo o servicio. `track`: moverlo en el inventario (si no existe, la compra lo crea)."""
    description: str = Field(min_length=1, max_length=300)
    quantity: LineQuantity = Decimal("1")
    unit_price: UnitPrice
    item_id: uuid.UUID | None = None
    track: bool = True
    category: Literal["merchandise", "raw_material", "packaging", "in_process", "finished", "in_transit"] = "merchandise"


class LineOut(Out):
    id: uuid.UUID
    item_id: uuid.UUID | None
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal

    @field_serializer("unit_price")
    def _price(self, v: Decimal) -> str:
        return trim_cost(v)


class TransactionIn(In):
    type: TxType
    transaction_date: date
    ncf: str | None = Field(None, max_length=30)
    third_party_name: str | None = Field(None, max_length=200)      # obligatorio en ventas y compras (lo exige el servicio)
    third_party_rnc: str | None = Field(None, max_length=30)
    taxable_amount: Money
    itbis_treatment: Treatment = "rate"
    concept: str | None = Field(None, max_length=300)
    account_code: str | None = Field(None, max_length=20)
    lines: list[LineIn] | None = Field(None, max_length=200)
    # Ventas con artículos que faltan en el inventario. strict: solo avisa (y rechaza si no alcanza la existencia).
    # create: crea los que no existen, para que la venta quede en el kardex. cover: además cubre lo que falte con un ajuste.
    stock_policy: Literal["strict", "create", "cover"] = "strict"
    itbis_rate: Rate | None = None  # solo con tratamiento "rate"; si falta se usa la tasa predeterminada
    itbis_amount: Money | None = None  # solo con tratamiento "manual"
    exempt_amount: NonNegMoney = Decimal("0.00")
    withheld_amount: NonNegMoney = Decimal("0.00")
    notes: str | None = Field(None, max_length=2000)
    # Formatos DGII (v1.6). Los códigos se validan contra los catálogos oficiales en el servidor.
    purchase_class: Code = None
    income_type: Code = None
    payment_method: Code = None
    modified_ncf: str | None = Field(None, max_length=30)
    payment_date: date | None = None
    services_amount: NonNegMoney | None = None
    itbis_withheld: NonNegMoney | None = None
    itbis_proportional: NonNegMoney | None = None
    itbis_to_cost: NonNegMoney | None = None
    itbis_perceived: NonNegMoney | None = None
    isr_withholding_type: Code = None
    isr_withheld: NonNegMoney | None = None
    isr_perceived: NonNegMoney | None = None
    selective_tax: NonNegMoney | None = None
    other_taxes: NonNegMoney | None = None
    legal_tip: NonNegMoney | None = None
    paid_cash: NonNegMoney | None = None
    paid_bank: NonNegMoney | None = None
    paid_card: NonNegMoney | None = None
    paid_credit: NonNegMoney | None = None
    paid_gift: NonNegMoney | None = None
    paid_barter: NonNegMoney | None = None
    paid_other: NonNegMoney | None = None


class TransactionUpdate(In):
    transaction_date: date | None = None
    ncf: str | None = Field(None, max_length=30)
    third_party_name: str | None = Field(None, min_length=1, max_length=200)
    third_party_rnc: str | None = Field(None, max_length=30)
    taxable_amount: Money | None = None
    itbis_treatment: Treatment | None = None
    concept: str | None = Field(None, max_length=300)
    account_code: str | None = Field(None, max_length=20)
    lines: list[LineIn] | None = Field(None, max_length=200)   # ausente = no tocar las líneas
    stock_policy: Literal["strict", "create", "cover"] = "strict"
    itbis_rate: Rate | None = None
    itbis_amount: Money | None = None
    exempt_amount: NonNegMoney | None = None
    withheld_amount: NonNegMoney | None = None
    notes: str | None = Field(None, max_length=2000)
    # Formatos DGII (v1.6). Los códigos se validan contra los catálogos oficiales en el servidor.
    purchase_class: Code = None
    income_type: Code = None
    payment_method: Code = None
    modified_ncf: str | None = Field(None, max_length=30)
    payment_date: date | None = None
    services_amount: NonNegMoney | None = None
    itbis_withheld: NonNegMoney | None = None
    itbis_proportional: NonNegMoney | None = None
    itbis_to_cost: NonNegMoney | None = None
    itbis_perceived: NonNegMoney | None = None
    isr_withholding_type: Code = None
    isr_withheld: NonNegMoney | None = None
    isr_perceived: NonNegMoney | None = None
    selective_tax: NonNegMoney | None = None
    other_taxes: NonNegMoney | None = None
    legal_tip: NonNegMoney | None = None
    paid_cash: NonNegMoney | None = None
    paid_bank: NonNegMoney | None = None
    paid_card: NonNegMoney | None = None
    paid_credit: NonNegMoney | None = None
    paid_gift: NonNegMoney | None = None
    paid_barter: NonNegMoney | None = None
    paid_other: NonNegMoney | None = None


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
    concept: str | None
    account_code: str | None
    lines: list[LineOut] = []
    purchase_class: str | None
    income_type: str | None
    payment_method: str | None
    modified_ncf: str | None
    payment_date: date | None
    services_amount: Decimal
    itbis_withheld: Decimal
    itbis_proportional: Decimal
    itbis_to_cost: Decimal
    itbis_perceived: Decimal
    isr_withholding_type: str | None
    isr_withheld: Decimal
    isr_perceived: Decimal
    selective_tax: Decimal
    other_taxes: Decimal
    legal_tip: Decimal
    paid_cash: Decimal
    paid_bank: Decimal
    paid_card: Decimal
    paid_credit: Decimal
    paid_gift: Decimal
    paid_barter: Decimal
    paid_other: Decimal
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
