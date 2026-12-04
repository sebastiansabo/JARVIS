"""Task 4 — a car expected on the trailer that did not arrive (R3): the yard
marks its Recepție task 'missing', which blocks the task with Dispo as the
responsible party and notifies the Dispo group to chase Curtici/transporter.

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_cursor, get_db, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
import logistics.routes.tasks as tasks_routes  # noqa: E402
from logistics.repositories.group_repository import GroupRepository  # noqa: E402
from logistics.repositories.history_repository import HistoryRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.services.intake import apply_event  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402


class _FakeUser:
    def __init__(self, company_id, can_access_logistics=True):
        self.company_id = company_id
        self.can_access_logistics = can_access_logistics
        self.id = 9
        self.name = 'Yard User'
        self.email = 'yard@example.com'
        self.is_authenticated = True


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True
    return flask_app


@pytest.fixture
def groups_cleanup(require_real_db):
    def _wipe():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_group_members WHERE company_id = %s', (TEST_COMPANY_ID,))
            conn.commit()
        finally:
            release_db(conn)
    _wipe()
    yield
    _wipe()


def _client(app, monkeypatch):
    user = _FakeUser(TEST_COMPANY_ID)
    monkeypatch.setattr(vehicles_routes, 'current_user', user)
    monkeypatch.setattr(tasks_routes, 'current_user', user)
    return app.test_client()


def _vehicle_and_task(order_ref):
    created = apply_event({
        'order_ref': order_ref, 'code': 'Transport in derulare', 'event_ts': 1000,
        'payload': {'company_id': TEST_COMPANY_ID, 'vin': 'WVWZZZ1KZAW000900', 'destinatie': 'Intern'},
    })
    return created['vehicle_id'], TaskRepository().get_open_reception_task(created['vehicle_id'])


def test_missing_blocks_task_with_dispo_and_notifies(app, monkeypatch, groups_cleanup, logistics_cleanup):
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Dispo', [555])
    calls = []
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_users',
                        lambda user_ids, title, message=None, **kw: calls.append(list(user_ids)))

    vehicle_id, task = _vehicle_and_task('AW-MISS-01')
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/tasks/{task["id"]}/missing',
                    json={'note': 'Nu a sosit pe trailer'})
    assert r.status_code == 200

    moved = TaskRepository().get_task_by_id(task['id'])
    assert moved['status'] == 'Blocat'
    assert moved['block_reason'] == 'Dispo'
    assert moved['block_next_action']

    events = [h['event_type'] for h in HistoryRepository().list_history_for_vehicle(vehicle_id)]
    assert 'reception_missing' in events
    assert calls and 555 in calls[0]


def test_missing_requires_logistics_flag(app, monkeypatch, logistics_cleanup):
    vehicle_id, task = _vehicle_and_task('AW-MISS-02')
    user = _FakeUser(TEST_COMPANY_ID, can_access_logistics=False)
    monkeypatch.setattr(vehicles_routes, 'current_user', user)
    monkeypatch.setattr(tasks_routes, 'current_user', user)
    r = app.test_client().post(f'/api/logistics/tasks/{task["id"]}/missing', json={})
    assert r.status_code == 403
