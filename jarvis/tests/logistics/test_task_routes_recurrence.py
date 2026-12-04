"""Task routes — complete endpoint + recurrence on create.

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_task_routes_recurrence.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_OTHER = 990055


class _FakeUser:
    def __init__(self, company_id):
        self.id = 7
        self.company_id = company_id
        self.can_access_logistics = True
        self.can_access_settings = False
        self.is_authenticated = True
        self.name = 'Task Tester'
        self.email = 'task@example.com'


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
        {'order_ref': ref, 'model': 'A4', 'company_id': TEST_COMPANY_ID})


def _task(vehicle_id, **kw):
    data = {'vehicle_id': vehicle_id, 'action': 'Spălare', 'type': 'Îngrijire',
            'company_id': TEST_COMPANY_ID, 'status': 'De făcut'}
    data.update(kw)
    return TaskRepository().create_task(data)


def test_create_with_recurrence_persists(app, monkeypatch, require_real_db, logistics_cleanup):
    v = _vehicle('AW-TR-1')
    c = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = c.post('/api/logistics/tasks',
               json={'vehicle_id': v['id'], 'action': 'Spălare', 'type': 'Îngrijire', 'recurrence_days': 30})
    assert r.status_code in (200, 201)
    assert TaskRepository().list_tasks({'vehicle_id': v['id']})[0]['recurrence_days'] == 30


def test_complete_route_rolls_and_guards(app, monkeypatch, require_real_db, logistics_cleanup):
    v = _vehicle('AW-TR-2')
    t = _task(v['id'], recurrence_days=30)
    assert _client_as(app, monkeypatch, _OTHER).post(
        f'/api/logistics/tasks/{t["id"]}/complete').status_code == 403
    r = _client_as(app, monkeypatch, TEST_COMPANY_ID).post(
        f'/api/logistics/tasks/{t["id"]}/complete', json={})
    assert r.status_code == 200
    assert r.get_json()['next'] is not None


def test_complete_route_404_missing(app, monkeypatch, require_real_db, logistics_cleanup):
    assert _client_as(app, monkeypatch, TEST_COMPANY_ID).post(
        '/api/logistics/tasks/99999999/complete').status_code == 404
