"""Checklist toggle route — tick a destination-checklist item per car.

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_checklist_route.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_OTHER = 990055


class _FakeUser:
    def __init__(self, company_id):
        self.id = 9
        self.company_id = company_id
        self.can_access_logistics = True
        self.can_access_settings = False
        self.is_authenticated = True
        self.name = 'Checklist Tester'
        self.email = 'cl@example.com'


@pytest.fixture
def app():
    a = Flask(__name__)
    a.register_blueprint(logistics_bp)
    a.config['TESTING'] = True
    a.config['LOGIN_DISABLED'] = True
    return a


def _client_as(app, monkeypatch, company_id):
    monkeypatch.setattr(vehicles_routes, 'current_user', _FakeUser(company_id))
    return app.test_client()


def _vehicle(ref):
    return LogisticsVehicleRepository().create_vehicle(
        {'order_ref': ref, 'model': 'A4', 'company_id': TEST_COMPANY_ID, 'destinatie': 'Intern'})


def test_checklist_toggle_own_company(app, monkeypatch, require_real_db, logistics_cleanup):
    v = _vehicle('AW-CR-1')
    r = _client_as(app, monkeypatch, TEST_COMPANY_ID).post(
        f'/api/logistics/vehicles/{v["id"]}/checklist', json={'label': 'Inspecție PDI', 'done': True})
    assert r.status_code == 200
    assert 'Inspecție PDI' in LogisticsVehicleRepository().get_vehicle_by_id(v['id'])['checklist_done']


def test_checklist_toggle_other_company_403(app, monkeypatch, require_real_db, logistics_cleanup):
    v = _vehicle('AW-CR-2')
    r = _client_as(app, monkeypatch, _OTHER).post(
        f'/api/logistics/vehicles/{v["id"]}/checklist', json={'label': 'X', 'done': True})
    assert r.status_code == 403


def test_checklist_toggle_missing_label_400(app, monkeypatch, require_real_db, logistics_cleanup):
    v = _vehicle('AW-CR-3')
    r = _client_as(app, monkeypatch, TEST_COMPANY_ID).post(
        f'/api/logistics/vehicles/{v["id"]}/checklist', json={'done': True})
    assert r.status_code == 400
