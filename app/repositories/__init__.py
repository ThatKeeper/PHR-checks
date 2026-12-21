from app.models import (
    Account, CashMovement, Document, EquityEntry, FixedAsset, InventoryItem, Liability, ProductionOrder, Quotation, Transaction, VoidedNcf,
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


class VoidedNcfRepository(ClientScopedRepository[VoidedNcf]):
    model = VoidedNcf


class AccountRepository(ClientScopedRepository[Account]):
    model = Account


class ProductionRepository(ClientScopedRepository[ProductionOrder]):
    model = ProductionOrder
