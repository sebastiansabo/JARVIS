"""enrich_orders — per-order car value / advance invoiced / remaining / status / next_step.

DB-backed (require_real_db).
"""
import os
os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import uuid
from decimal import Decimal

import pytest

from database import get_db, get_cursor, release_db
from accounting.facturare.repositories.invoice_storage_repository import InvoiceStorageRepository
from accounting.facturare.models import InvoiceTypeEnum, InvoiceStateEnum
from accounting.facturare.services.invoice_state_machine import InvoiceStateMachine
from accounting.facturare.services.order_lookup import enrich_orders

SUPPLIER_ID, CUSTOMER_ID = 16, 18


@pytest.fixture
def seeded(require_real_db):
    repo = InvoiceStorageRepository()
    tag = uuid.uuid4().hex[:8].upper()
    ord_a, ord_b, absent = f"OA-{tag}", f"OB-{tag}", f"NONE-{tag}"
    c = repo.create_contract(f"TEST-ENR-{tag}", SUPPLIER_ID, CUSTOMER_ID)
    a = repo.create_anexa(c["id"], 1)
    la = repo.create_anexa_line(a["id"], 1, "Audi A", Decimal("10000"), Decimal("10000"), nr_comanda=ord_a)
    lb = repo.create_anexa_line(a["id"], 2, "Audi B", Decimal("20000"), Decimal("20000"), nr_comanda=ord_b)
    lids = [la["id"], lb["id"]]
    # proportional over 10000/20000 -> A:1000 B:2000 for a 3000 total
    repo.create_invoice(a["id"], InvoiceTypeEnum.PROFORMA, InvoiceStateEnum.DRAFT, Decimal("3000"),
                        split_mode="proportional", line_ids=lids, invoice_number=1)
    repo.create_invoice(a["id"], InvoiceTypeEnum.INVOICE, InvoiceStateEnum.DRAFT, Decimal("3000"),
                        total_amount_ron=Decimal("15000"), split_mode="proportional",
                        line_ids=lids, invoice_number=9000001)
    yield repo, ord_a, ord_b, absent, a["id"]
    conn = get_db(); cur = get_cursor(conn)
    try:
        cur.execute("DELETE FROM facturare_invoices WHERE anexa_id = %s", (a["id"],))
        cur.execute("DELETE FROM facturare_contracts WHERE id = %s", (c["id"],))
        conn.commit()
    finally:
        release_db(conn)


def test_enrich_orders_per_car_value_advance_remaining_status(seeded):
    repo, ord_a, ord_b, absent, _anexa = seeded
    out = enrich_orders(repo, InvoiceStateMachine(repo), [f" {ord_a} ", ord_b, absent])

    assert absent not in out  # unknown order absent

    a = out[ord_a]
    assert a["car_value_eur"] == 10000.0
    assert a["advance_invoiced_eur"] == 1000.0
    assert a["remaining_to_invoice_eur"] == 9000.0
    assert a["car_status"] == "INVOICED"
    assert isinstance(a["next_step"], list)

    b = out[ord_b]
    assert b["car_value_eur"] == 20000.0
    assert b["advance_invoiced_eur"] == 2000.0
    assert b["remaining_to_invoice_eur"] == 18000.0
