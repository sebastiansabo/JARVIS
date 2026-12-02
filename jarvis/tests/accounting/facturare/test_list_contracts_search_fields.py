"""list_contracts exposes per-contract order numbers + VINs (for Comenzi search).

DB-backed; uses the dir-scoped require_real_db fixture.
"""
import os
os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import uuid
from decimal import Decimal

import pytest

from database import get_db, get_cursor, release_db
from accounting.facturare.repositories.invoice_storage_repository import InvoiceStorageRepository

SUPPLIER_ID, CUSTOMER_ID = 16, 18


@pytest.fixture
def seeded(require_real_db):
    repo = InvoiceStorageRepository()
    tag = uuid.uuid4().hex[:8].upper()
    ref = f"TEST-SRCH-{tag}"
    c = repo.create_contract(ref, SUPPLIER_ID, CUSTOMER_ID)
    a = repo.create_anexa(c["id"], 1)
    repo.create_anexa_line(a["id"], 1, "Audi Q3 Test", Decimal("10000"), Decimal("10000"),
                           nr_comanda=f"ORD-{tag}-A", vin=f"VIN{tag}AAA")
    repo.create_anexa_line(a["id"], 2, "Audi Q5 Test", Decimal("20000"), Decimal("20000"),
                           nr_comanda=f"ORD-{tag}-B", vin=f"VIN{tag}BBB")
    yield repo, ref, tag
    conn = get_db(); cur = get_cursor(conn)
    try:
        cur.execute("DELETE FROM facturare_contracts WHERE id = %s", (c["id"],)); conn.commit()
    finally:
        release_db(conn)


def test_list_contracts_includes_order_numbers_and_vins(seeded):
    repo, ref, tag = seeded
    row = next(r for r in repo.list_contracts() if r["contract_ref"] == ref)
    assert set(row["order_numbers"]) == {f"ORD-{tag}-A", f"ORD-{tag}-B"}
    assert set(row["vins"]) == {f"VIN{tag}AAA", f"VIN{tag}BBB"}
