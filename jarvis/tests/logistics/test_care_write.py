"""Îngrijire-write path: POST /api/logistics/tasks must forward status +
measured_result (+ due_at) so the Fișa can log a done measurement (Finalizat)
or schedule a future care to-do. Write stays strictly own-company.

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_care_write.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_OTHER_COMPANY = 990055


class _FakeUser:
    def __init__(self, company_id):
        self.id = 1
        self.company_id = company_id
        self.can_access_logistics = True
        self.can_access_settings = False
        self.is_authenticated = True
        self.name = 'Care Tester'
        self.email = 'care@example.com'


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


def _seed_vehicle():
    return LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-CARE-1', 'model': 'Audi A4', 'destinatie': 'AAP',
        'company_id': TEST_COMPANY_ID,
    })['id']


def test_care_log_done_sets_finalizat_and_measured_result(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/tasks', json={
        'vehicle_id': vid, 'action': 'Verificare baterie 12V', 'type': 'Îngrijire',
        'status': 'Finalizat', 'measured_result': {'value': 12.6, 'unit': 'V'},
    })
    assert r.status_code == 201
    task = r.get_json()['task']
    assert task['status'] == 'Finalizat'
    assert task['measured_result'] == {'value': 12.6, 'unit': 'V'}


def test_care_without_status_uses_schema_default(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/tasks', json={
        'vehicle_id': vid, 'action': 'Programează RAR', 'type': 'Îngrijire',
    })
    assert r.status_code == 201
    assert r.get_json()['task']['status'] == 'De făcut'


def test_care_write_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()  # vehicle in TEST_COMPANY_ID
    client = _client_as(app, monkeypatch, _OTHER_COMPANY)  # caller in another company
    r = client.post('/api/logistics/tasks', json={
        'vehicle_id': vid, 'action': 'x', 'type': 'Îngrijire', 'status': 'Finalizat',
    })
    assert r.status_code == 403
