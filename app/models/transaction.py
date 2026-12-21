import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, Date, Index, Numeric, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import ArchivableMixin, ClientScopedMixin, TimestampMixin

TRANSACTION_TYPES = ("sale", "purchase", "expense")


def _money():
    return mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))


class Transaction(ClientScopedMixin, TimestampMixin, ArchivableMixin, Base):
    """Ventas, compras y gastos en una sola tabla (`type`).

    No se imponen restricciones de signo a los importes base (pueden existir notas de crédito).
    El NCF no se repite con el RNC de quien lo emite: lo exige `check_duplicate_ncf` (no un índice, porque puede haber
    repetidos anteriores a la v1.7.1 que la persona debe revisar).
    """

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("client_id", "id", name="uq_transactions_client_id_id"),
        CheckConstraint("type IN ('sale','purchase','expense')", name="type_valid"),
        CheckConstraint("itbis_rate IS NULL OR (itbis_rate >= 0 AND itbis_rate <= 100)", name="itbis_rate_range"),
        CheckConstraint("exempt_amount >= 0", name="exempt_nonnegative"),
        CheckConstraint("withheld_amount >= 0", name="withheld_nonnegative"),
        Index("ix_transactions_client_id_type_date", "client_id", "type", "transaction_date"),
        Index("ix_transactions_client_id_ncf", "client_id", "ncf"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    ncf: Mapped[str | None] = mapped_column(String(19), nullable=True)
    third_party_name: Mapped[str] = mapped_column(String(200), nullable=False)
    third_party_rnc: Mapped[str | None] = mapped_column(String(20), nullable=True)
    taxable_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    itbis_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    itbis_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    exempt_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    withheld_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    concept: Mapped[str | None] = mapped_column(String(300), nullable=True)           # texto libre: en qué se gastó
    account_code: Mapped[str | None] = mapped_column(String(20), nullable=True)       # cuenta del catálogo del cliente

    # ---------------------------------------------------------------- Formatos DGII 606 / 607 (v1.6)
    # Códigos de dos dígitos según los catálogos de app/services/exports/dgii_catalogs.py
    purchase_class: Mapped[str | None] = mapped_column(String(2), nullable=True)      # 606: tipo de bienes y servicios
    income_type: Mapped[str | None] = mapped_column(String(2), nullable=True)         # 607: tipo de ingreso
    payment_method: Mapped[str | None] = mapped_column(String(2), nullable=True)      # 606 forma de pago / 607 forma de cobro
    modified_ncf: Mapped[str | None] = mapped_column(String(19), nullable=True)       # NCF afectado por nota de crédito/débito
    payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)            # 606 fecha de pago / 607 fecha de retención
    services_amount: Mapped[Decimal] = _money()                                       # parte del monto facturado que es servicio
    itbis_withheld: Mapped[Decimal] = _money()
    itbis_proportional: Mapped[Decimal] = _money()                                    # Art. 349
    itbis_to_cost: Mapped[Decimal] = _money()
    itbis_perceived: Mapped[Decimal] = _money()
    isr_withholding_type: Mapped[str | None] = mapped_column(String(2), nullable=True)
    isr_withheld: Mapped[Decimal] = _money()
    isr_perceived: Mapped[Decimal] = _money()
    selective_tax: Mapped[Decimal] = _money()                                         # ISC
    other_taxes: Mapped[Decimal] = _money()
    legal_tip: Mapped[Decimal] = _money()
    paid_cash: Mapped[Decimal] = _money()                                             # 607: formas de cobro
    paid_bank: Mapped[Decimal] = _money()
    paid_card: Mapped[Decimal] = _money()
    paid_credit: Mapped[Decimal] = _money()
    paid_gift: Mapped[Decimal] = _money()
    paid_barter: Mapped[Decimal] = _money()
    paid_other: Mapped[Decimal] = _money()
