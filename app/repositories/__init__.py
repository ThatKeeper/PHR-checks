from app.models import (
    CashMovement, Document, EquityEntry, FixedAsset, InventoryItem, Liability, Quotation, Transaction,
)
from app.repositories.scoped import ClientScopedRepository


class TransactionRepository(ClientScopedRepository[Transaction]):
    model = Transaction


class InventoryRepository(ClientScopedRepository[InventoryItem]):
    model = InventoryItem


class FixedAssetRepository(ClientScopedRepository[FixedAsset]):
    model = FixedAsset


class LiabilityRepository(ClientScopedRepository[Liability]):
    model = Liability


class EquityRepository(ClientScopedRepository[EquityEntry]):
    model = EquityEntry


class DocumentRepository(ClientScopedRepository[Document]):
    model = Document


class CashMovementRepository(ClientScopedRepository[CashMovement]):
    model = CashMovement


class QuotationRepository(ClientScopedRepository[Quotation]):
    model = Quotation
