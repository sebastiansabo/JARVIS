"""logistics_vehicle_costs — logistics-own cost lines on the Fișa (shown next to
the read-only CarPark costs). Repo tests here; routes in the Flask tests below.

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_vehicle_costs.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.cost_repository import LogisticsCostRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402


def _seed_vehicle():
    return LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-COST-1', 'model': 'Audi A4', 'company_id': TEST_COMPANY_ID,
    })['id']


def test_create_list_delete_cost(require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    repo = LogisticsCostRepository()

    row = repo.create({
        'vehicle_id': vid, 'company_id': TEST_COMPANY_ID, 'cost_type': 'transport',
        'amount': 1500, 'currency': 'EUR', 'description': 'Transport AW',
    })
    assert row['cost_type'] == 'transport'
    assert isinstance(row['amount'], float) and row['amount'] == 1500.0  # dict_from_row → float
    assert row['company_id'] == TEST_COMPANY_ID

    rows = repo.list_by_vehicle(vid)
    assert any(r['id'] == row['id'] for r in rows)

    assert repo.delete(row['id']) == 1
    assert all(r['id'] != row['id'] for r in repo.list_by_vehicle(vid))
