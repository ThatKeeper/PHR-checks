"""Datos de prueba mínimos y válidos para cada entidad."""
import uuid
from datetime import date
from decimal import Decimal

from app.models import Client, Document


def make_client(db, name="Empresa A SRL", rnc="101010101", **extra) -> Client:
    client = Client(legal_name=name, rnc=rnc, tax_regime="general", phone="8095550000", **extra)
    db.add(client)
    db.commit()
    return client


def make_document(db, client_id, **extra) -> Document:
    doc = Document(
        client_id=client_id, original_filename="factura.pdf", storage_key=f"clients/{uuid.uuid4()}.pdf",
        mime_type="application/pdf", extension="pdf", size_bytes=10, sha256="0" * 64, **extra,
    )
    db.add(doc)
    db.commit()
    return doc


def tx_data(**over) -> dict:
    data = dict(
        type="sale", transaction_date=date(2026, 1, 15), ncf="B0100000001", third_party_name="Cliente X",
        taxable_amount=Decimal("1000.00"), itbis_rate=Decimal("18.00"), itbis_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    data.update(over)
    return data


def inventory_data(**over) -> dict:
    data = dict(code="ART-001", name="Artículo", quantity=Decimal("10.000"), unit_cost=Decimal("5.00"), sale_price=Decimal("8.00"))
    data.update(over)
    return data


def asset_data(**over) -> dict:
    data = dict(name="Computadora", acquisition_date=date(2026, 1, 1), cost=Decimal("60000.00"), useful_life_years=Decimal("3"))
    data.update(over)
    return data


def concept_data(**over) -> dict:
    data = dict(concept="Concepto", amount=Decimal("500.00"))
    data.update(over)
    return data


def cash_data(**over) -> dict:
    data = dict(movement_date=date(2026, 2, 1), direction="inflow", category="Ventas", description="Cobro", amount=Decimal("100.00"))
    data.update(over)
    return data


def quotation_data(**over) -> dict:
    data = dict(quotation_number="COT-001", issue_date=date(2026, 3, 1))
    data.update(over)
    return data


def document_data(**over) -> dict:
    data = dict(
        original_filename="a.pdf", storage_key=f"clients/{uuid.uuid4()}.pdf", mime_type="application/pdf",
        extension="pdf", size_bytes=5, sha256="1" * 64,
    )
    data.update(over)
    return data
