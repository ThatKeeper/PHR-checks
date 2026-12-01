"""Los datos sobreviven a un reinicio del servidor (se descarta el pool y se vuelve a abrir)."""
from decimal import Decimal

from app.core.database import SessionLocal, engine
from app.repositories import InventoryRepository, TransactionRepository
from tests import factories as f


def test_data_survives_engine_restart(db):
    client = f.make_client(db, "Persistente SRL", "131313131")
    TransactionRepository(db, client.id).add(f.tx_data(taxable_amount=Decimal("99999999999.99"), total_amount=Decimal("99999999999.99")))
    InventoryRepository(db, client.id).add(f.inventory_data(quantity=Decimal("12.345")))
    db.commit()
    client_id = client.id
    db.close()

    engine.dispose()  # simula el reinicio: se cierran todas las conexiones

    with SessionLocal() as fresh:
        [tx] = TransactionRepository(fresh, client_id).list()
        assert tx.taxable_amount == Decimal("99999999999.99")
        [item] = InventoryRepository(fresh, client_id).list()
        assert item.quantity == Decimal("12.345")


def test_created_and_updated_timestamps_are_set(db):
    client = f.make_client(db)
    tx = TransactionRepository(db, client.id).add(f.tx_data())
    db.commit()
    assert tx.created_at is not None and tx.updated_at is not None
