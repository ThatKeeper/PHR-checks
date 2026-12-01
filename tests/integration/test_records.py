"""Auditoría, archivado y atomicidad de RecordService."""
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.errors import NotFound
from app.models import AuditLog, Transaction
from app.repositories import TransactionRepository
from app.services import audit
from app.services.records import Actor, RecordService
from tests import factories as f


def _service(db, client, admin):
    return RecordService(
        db, TransactionRepository(db, client.id), entity_type="transaction",
        actor=Actor(admin_user_id=admin["id"], ip_address="127.0.0.1"),
    )


def _logs(db, action=None):
    stmt = select(AuditLog).where(AuditLog.entity_type == "transaction").order_by(AuditLog.created_at)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    return list(db.scalars(stmt))


def test_create_update_archive_delete_are_audited(db, admin):
    client = f.make_client(db)
    svc = _service(db, client, admin)

    tx = svc.create(f.tx_data())
    [created] = _logs(db, "create")
    assert created.client_id == client.id and created.entity_id == str(tx.id)
    assert created.admin_user_id == admin["id"] and created.ip_address == "127.0.0.1"
    assert created.before_data is None and created.after_data["taxable_amount"] == "1000.00"

    svc.update(tx.id, {"notes": "revisada"})
    [updated] = _logs(db, "update")
    assert updated.before_data["notes"] is None and updated.after_data["notes"] == "revisada"

    svc.archive(tx.id)
    assert TransactionRepository(db, client.id).get(tx.id) is None
    assert _logs(db, "archive")[0].after_data["archived_at"] is not None

    svc.delete(tx.id)
    assert db.get(Transaction, tx.id) is None
    [deleted] = _logs(db, "delete")
    assert deleted.before_data["notes"] == "revisada" and deleted.after_data is None


def test_audit_failure_rolls_back_the_change(db, admin, monkeypatch):
    client = f.make_client(db)
    svc = _service(db, client, admin)

    def boom(*args, **kwargs):
        raise RuntimeError("auditoría caída")

    monkeypatch.setattr(audit, "record", boom)
    with pytest.raises(RuntimeError):
        svc.create(f.tx_data())
    assert TransactionRepository(db, client.id).count() == 0


def test_invalid_update_changes_nothing(db, admin):
    client = f.make_client(db)
    svc = _service(db, client, admin)
    tx = svc.create(f.tx_data())
    with pytest.raises(ValueError):
        svc.update(tx.id, {"notes": "no debe quedar", "client_id": uuid.uuid4()})
    assert TransactionRepository(db, client.id).get(tx.id).notes is None
    assert len(_logs(db, "update")) == 0


def test_service_cannot_touch_other_clients_records(db, admin):
    a, b = f.make_client(db, "A", "1"), f.make_client(db, "B", "2")
    tx = _service(db, a, admin).create(f.tx_data())
    svc_b = _service(db, b, admin)
    for op in (lambda: svc_b.update(tx.id, {"notes": "x"}), lambda: svc_b.archive(tx.id), lambda: svc_b.delete(tx.id)):
        with pytest.raises(NotFound):
            op()
    assert TransactionRepository(db, a.id).get(tx.id) is not None


def test_snapshot_keeps_decimal_precision_and_scrubs_secrets():
    tx = Transaction(**f.tx_data(taxable_amount=Decimal("1234.50")))
    snap = audit.snapshot(tx)
    assert snap["taxable_amount"] == "1234.50"
    assert snap["transaction_date"] == "2026-01-15"
    scrubbed = audit._scrub({"password": "x", "nested": {"api_token": "y", "ok": 1}, "list": [{"secret": "z"}]})
    assert scrubbed == {"password": "[omitido]", "nested": {"api_token": "[omitido]", "ok": 1}, "list": [{"secret": "[omitido]"}]}
