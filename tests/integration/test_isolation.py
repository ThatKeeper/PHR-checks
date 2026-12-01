"""El aislamiento por cliente se prueba en DOS capas: repositorio y base de datos."""
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import CashMovement, DocumentTransaction, QuotationItem, Transaction
from app.repositories import (
    CashMovementRepository, DocumentRepository, EquityRepository, FixedAssetRepository, InventoryRepository,
    LiabilityRepository, QuotationRepository, TransactionRepository,
)
from app.repositories.scoped import CrossClientAccess
from tests import factories as f

REPOS = [
    (TransactionRepository, f.tx_data),
    (InventoryRepository, f.inventory_data),
    (FixedAssetRepository, f.asset_data),
    (LiabilityRepository, f.concept_data),
    (EquityRepository, f.concept_data),
    (CashMovementRepository, f.cash_data),
    (QuotationRepository, f.quotation_data),
    (DocumentRepository, f.document_data),
]


@pytest.mark.parametrize("repo_cls,data", REPOS, ids=[r.__name__ for r, _ in REPOS])
def test_every_module_is_isolated_between_clients(db, repo_cls, data):
    a, b = f.make_client(db, "A", "1"), f.make_client(db, "B", "2")
    created = repo_cls(db, a.id).add(data())
    db.commit()

    assert repo_cls(db, a.id).get(created.id).id == created.id
    assert repo_cls(db, a.id).count() == 1
    other = repo_cls(db, b.id)
    assert other.get(created.id) is None
    assert other.get(created.id, include_archived=True) is None
    assert other.list() == []
    assert other.count() == 0


def test_repository_refuses_to_mutate_foreign_records(db):
    a, b = f.make_client(db, "A", "1"), f.make_client(db, "B", "2")
    tx = TransactionRepository(db, a.id).add(f.tx_data())
    db.commit()
    repo_b = TransactionRepository(db, b.id)
    with pytest.raises(CrossClientAccess):
        repo_b.update(tx, {"notes": "x"})
    with pytest.raises(CrossClientAccess):
        repo_b.archive(tx)
    with pytest.raises(CrossClientAccess):
        repo_b.delete(tx)
    assert CrossClientAccess.status_code == 404  # no revela que el registro existe


def test_client_id_cannot_be_injected_or_changed(db):
    a, b = f.make_client(db, "A", "1"), f.make_client(db, "B", "2")
    repo = TransactionRepository(db, a.id)
    with pytest.raises(ValueError):
        repo.add(f.tx_data(client_id=b.id))
    tx = repo.add(f.tx_data())
    for field in ("client_id", "id", "created_at", "archived_at"):
        with pytest.raises(ValueError):
            repo.update(tx, {field: None})
    with pytest.raises(ValueError):
        repo.update(tx, {"campo_inexistente": 1})


def test_repository_requires_client_id(db):
    with pytest.raises(ValueError):
        TransactionRepository(db, None)


def test_archived_records_are_hidden_but_kept(db):
    a = f.make_client(db)
    repo = TransactionRepository(db, a.id)
    tx = repo.add(f.tx_data())
    repo.archive(tx)
    db.commit()
    assert repo.get(tx.id) is None and repo.count() == 0
    assert repo.get(tx.id, include_archived=True).archived_at is not None
    repo.restore(tx)
    db.commit()
    assert repo.get(tx.id) is not None


# ---------------------------------------------------------------- base de datos (sin pasar por el repositorio)
def _rollback_on_integrity_error(db):
    db.rollback()


def test_db_rejects_row_without_client_or_with_unknown_client(db):
    base = f.tx_data()
    db.add(Transaction(client_id=None, **base))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(Transaction(client_id=uuid.uuid4(), **base))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_db_rejects_document_link_across_clients(db):
    a, b = f.make_client(db, "A", "1"), f.make_client(db, "B", "2")
    tx_a = TransactionRepository(db, a.id).add(f.tx_data())
    doc_b = f.make_document(db, b.id)
    db.commit()
    db.add(DocumentTransaction(client_id=a.id, document_id=doc_b.id, transaction_id=tx_a.id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(DocumentTransaction(client_id=b.id, document_id=doc_b.id, transaction_id=tx_a.id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_db_accepts_document_link_within_the_same_client(db):
    a = f.make_client(db)
    tx = TransactionRepository(db, a.id).add(f.tx_data())
    doc = f.make_document(db, a.id)
    db.commit()
    db.add(DocumentTransaction(client_id=a.id, document_id=doc.id, transaction_id=tx.id))
    db.commit()


def test_db_rejects_cash_movement_with_foreign_document(db):
    a, b = f.make_client(db, "A", "1"), f.make_client(db, "B", "2")
    doc_b = f.make_document(db, b.id)
    db.add(CashMovement(client_id=a.id, document_id=doc_b.id, **f.cash_data()))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(CashMovement(client_id=b.id, document_id=doc_b.id, **f.cash_data()))
    db.commit()


def test_db_rejects_quotation_item_with_foreign_quotation(db):
    a, b = f.make_client(db, "A", "1"), f.make_client(db, "B", "2")
    quotation_a = QuotationRepository(db, a.id).add(f.quotation_data())
    db.commit()
    item = dict(quotation_id=quotation_a.id, description="Servicio", quantity=Decimal("1"), unit_price=Decimal("10"), line_total=Decimal("10"))
    db.add(QuotationItem(client_id=b.id, **item))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    db.add(QuotationItem(client_id=a.id, **item))
    db.commit()


def test_inventory_code_is_unique_per_client_and_freed_on_archive(db):
    a, b = f.make_client(db, "A", "1"), f.make_client(db, "B", "2")
    repo_a = InventoryRepository(db, a.id)
    first = repo_a.add(f.inventory_data())
    InventoryRepository(db, b.id).add(f.inventory_data())  # mismo código en otro cliente: permitido
    db.commit()

    with pytest.raises(IntegrityError):
        repo_a.add(f.inventory_data())
    db.rollback()

    repo_a.archive(repo_a.get(first.id))
    db.commit()
    repo_a.add(f.inventory_data())  # el archivado libera el código
    db.commit()


def test_check_constraints_reject_invalid_data(db):
    a = f.make_client(db)
    cases = [
        (TransactionRepository, f.tx_data(type="devolucion")),
        (TransactionRepository, f.tx_data(itbis_rate=Decimal("150"))),
        (InventoryRepository, f.inventory_data(quantity=Decimal("-1"))),
        (FixedAssetRepository, f.asset_data(useful_life_years=Decimal("0"))),
        (FixedAssetRepository, f.asset_data(residual_value=Decimal("70000"))),
        (CashMovementRepository, f.cash_data(direction="otro")),
        (CashMovementRepository, f.cash_data(amount=Decimal("0"))),
        (DocumentRepository, f.document_data(classification_status="x")),
    ]
    for repo_cls, data in cases:
        with pytest.raises(IntegrityError):
            repo_cls(db, a.id).add(data)
        db.rollback()


def test_negative_amounts_are_allowed_on_transactions(db):
    """Notas de crédito: no se prohíben importes negativos sin revisar el significado contable."""
    a = f.make_client(db)
    TransactionRepository(db, a.id).add(
        f.tx_data(taxable_amount=Decimal("-500.00"), itbis_amount=Decimal("-90.00"), total_amount=Decimal("-590.00"))
    )
    db.commit()


def test_ncf_is_not_globally_unique(db):
    """La duplicidad de NCF es una validación de servicio, no una restricción global."""
    a, b = f.make_client(db, "A", "1"), f.make_client(db, "B", "2")
    for client in (a, b, a):
        TransactionRepository(db, client.id).add(f.tx_data())
    db.commit()
    assert TransactionRepository(db, a.id).count() == 2
