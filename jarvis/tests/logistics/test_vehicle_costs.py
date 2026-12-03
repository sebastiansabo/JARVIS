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


# ── Routes + aggregate ──

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.services.vehicle_detail import build_vehicle_detail  # noqa: E402

_OTHER_COMPANY = 990055


class _FakeUser:
    def __init__(self, company_id):
        self.id = 7
        self.company_id = company_id
        self.can_access_logistics = True
        self.can_access_settings = False
        self.is_authenticated = True
        self.name = 'Cost Tester'
        self.email = 'cost@example.com'


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True
    return flask_app


def _client_as(app, monkeypatch, company_id):
    monkeypatch.setattr(vehicles_routes, 'current_user', _FakeUser(company_id))
    return app.test_client()


def test_cost_route_own_company_creates_and_aggregate_includes_it(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(f'/api/logistics/vehicles/{vid}/costs', json={
        'cost_type': 'transport', 'amount': 1500, 'currency': 'EUR', 'description': 'x',
    })
    assert r.status_code == 201
    cost = r.get_json()['cost']
    assert cost['company_id'] == TEST_COMPANY_ID
    detail = build_vehicle_detail(vid)
    assert any(c['id'] == cost['id'] for c in detail['logistics_costs'])


def test_cost_route_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()  # vehicle in TEST_COMPANY_ID
    client = _client_as(app, monkeypatch, _OTHER_COMPANY)
    r = client.post(f'/api/logistics/vehicles/{vid}/costs', json={'cost_type': 'transport', 'amount': 1})
    assert r.status_code == 403


def test_cost_delete_own_then_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    repo = LogisticsCostRepository()
    own = repo.create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID, 'cost_type': 'rar', 'amount': 50})
    other = repo.create({'vehicle_id': vid, 'company_id': _OTHER_COMPANY, 'cost_type': 'rar', 'amount': 50})

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    assert client.delete(f'/api/logistics/costs/{own["id"]}').status_code == 200
    assert repo.get_by_id(own['id']) is None
    # a cost stamped to another company can't be deleted by this caller
    assert client.delete(f'/api/logistics/costs/{other["id"]}').status_code == 403
    assert repo.get_by_id(other['id']) is not None
