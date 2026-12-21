"""Esquemas de inventario, activos fijos, pasivos, patrimonio, flujo de caja, cotizaciones y ajustes."""
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, computed_field, field_serializer, model_validator

from app.schemas.common import In, Money, NonNegMoney, Out, PositiveMoney, Quantity, Rate, trim_cost
from app.services.accounting.money import q2


# ------------------------------------------------------------------ inventario
UnitCost = Annotated[Decimal, Field(max_digits=18, decimal_places=6, ge=0)]
Category = Literal["merchandise", "raw_material", "packaging", "in_process", "finished", "in_transit"]


class InventoryIn(In):
    code: str | None = Field(None, max_length=50)     # vacío = el siguiente código libre
    name: str = Field(min_length=1, max_length=200)
    quantity: Quantity = Decimal("0")
    unit_cost: UnitCost = Decimal("0.00")
    sale_price: NonNegMoney = Decimal("0.00")
    category: Category = "merchandise"
    unit: str = Field("unidad", min_length=1, max_length=20)
    min_stock: Quantity = Decimal("0")


class InventoryUpdate(In):
    code: str | None = Field(None, min_length=1, max_length=50)
    name: str | None = Field(None, min_length=1, max_length=200)
    quantity: Quantity | None = None
    unit_cost: UnitCost | None = None
    sale_price: NonNegMoney | None = None
    category: Category | None = None
    unit: str | None = Field(None, min_length=1, max_length=20)
    min_stock: Quantity | None = None


class StockAdjustIn(In):
    """Ajuste de existencia (con signo) o merma (siempre sale)."""
    kind: Literal["adjustment", "waste"]
    quantity: Decimal = Field(max_digits=14, decimal_places=3)
    movement_date: date
    notes: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def _nonzero(self):
        if self.quantity == 0 or (self.kind == "waste" and self.quantity < 0):
            raise ValueError("Indica una cantidad mayor que cero (en un ajuste puede ser negativa).")
        return self


class InventoryOut(Out):
    id: uuid.UUID
    code: str
    name: str
    quantity: Decimal
    unit_cost: Decimal
    sale_price: Decimal
    category: str
    unit: str
    min_stock: Decimal
    archived_at: datetime | None

    @field_serializer("unit_cost")
    def _cost(self, v: Decimal) -> str:
        return trim_cost(v)

    @computed_field
    @property
    def low_stock(self) -> bool:
        return self.min_stock > 0 and self.quantity <= self.min_stock

    @computed_field
    @property
    def subtotal(self) -> Decimal:  # existencia × costo unitario
        return q2(self.quantity * self.unit_cost)


# ------------------------------------------------------------------ activos fijos
class AssetIn(In):
    name: str = Field(min_length=1, max_length=200)
    acquisition_date: date
    cost: NonNegMoney
    useful_life_years: Decimal = Field(max_digits=8, decimal_places=2, gt=0)
    depreciation_method: Literal["straight_line"] = "straight_line"
    residual_value: NonNegMoney = Decimal("0.00")
    account_code: str | None = Field(None, max_length=20)

    @model_validator(mode="after")
    def _residual_not_above_cost(self):
        if self.residual_value > self.cost:
            raise ValueError("El valor residual no puede superar el costo.")
        return self


class AssetUpdate(In):
    name: str | None = Field(None, min_length=1, max_length=200)
    acquisition_date: date | None = None
    cost: NonNegMoney | None = None
    useful_life_years: Decimal | None = Field(None, max_digits=8, decimal_places=2, gt=0)
    depreciation_method: Literal["straight_line"] | None = None
    residual_value: NonNegMoney | None = None
    account_code: str | None = Field(None, max_length=20)


class AssetOut(Out):
    id: uuid.UUID
    name: str
    acquisition_date: date
    cost: Decimal
    useful_life_years: Decimal
    depreciation_method: str
    residual_value: Decimal
    account_code: str | None
    archived_at: datetime | None
    depreciable_base: Decimal
    monthly_depreciation: Decimal
    total_months: int
    months_elapsed: int
    accumulated_depreciation: Decimal
    book_value: Decimal
    fully_depreciated: bool


# ------------------------------------------------------------------ pasivos y patrimonio
class ConceptIn(In):
    concept: str = Field(min_length=1, max_length=200)
    amount: Money
    account_code: str | None = Field(None, max_length=20)
    effective_date: date | None = None
    notes: str | None = Field(None, max_length=2000)


class ConceptUpdate(In):
    concept: str | None = Field(None, min_length=1, max_length=200)
    amount: Money | None = None
    account_code: str | None = Field(None, max_length=20)
    effective_date: date | None = None
    notes: str | None = Field(None, max_length=2000)


class ConceptOut(Out):
    id: uuid.UUID
    concept: str
    amount: Decimal
    account_code: str | None
    effective_date: date | None
    notes: str | None


# ------------------------------------------------------------------ flujo de caja
Direction = Literal["inflow", "outflow"]


class CashIn(In):
    movement_date: date
    direction: Direction
    category: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=500)
    amount: PositiveMoney


class CashUpdate(In):
    movement_date: date | None = None
    direction: Direction | None = None
    category: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, min_length=1, max_length=500)
    amount: PositiveMoney | None = None


class CashOut(Out):
    id: uuid.UUID
    movement_date: date
    direction: str
    category: str
    description: str
    amount: Decimal


# ------------------------------------------------------------------ cotizaciones (estructura provisional)
class QuotationItemIn(In):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(max_digits=14, decimal_places=3, gt=0)
    unit_price: NonNegMoney


class QuotationItemOut(Out):
    id: uuid.UUID
    description: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal


class QuotationIn(In):
    quotation_number: str = Field(min_length=1, max_length=50)
    issue_date: date
    valid_until: date | None = None
    status: str = Field("draft", min_length=1, max_length=32)
    tax_amount: NonNegMoney = Decimal("0.00")
    notes: str | None = Field(None, max_length=2000)
    items: list[QuotationItemIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _dates(self):
        if self.valid_until and self.valid_until < self.issue_date:
            raise ValueError("La fecha de validez no puede ser anterior a la de emisión.")
        return self


class QuotationUpdate(In):
    quotation_number: str | None = Field(None, min_length=1, max_length=50)
    issue_date: date | None = None
    valid_until: date | None = None
    status: str | None = Field(None, min_length=1, max_length=32)
    tax_amount: NonNegMoney | None = None
    notes: str | None = Field(None, max_length=2000)
    items: list[QuotationItemIn] | None = Field(None, min_length=1, max_length=200)


class QuotationOut(Out):
    id: uuid.UUID
    quotation_number: str
    issue_date: date
    valid_until: date | None
    status: str
    subtotal: Decimal
    tax_amount: Decimal
    total: Decimal
    notes: str | None
    archived_at: datetime | None
    items: list[QuotationItemOut] = []


# ------------------------------------------------------------------ ajustes fiscales
class TaxSettings(In):
    itbis_default_rate: Rate
    isr_rate: Rate | None = None


class TaxSettingsOut(Out):
    itbis_default_rate: Decimal
    isr_rate: Decimal | None
