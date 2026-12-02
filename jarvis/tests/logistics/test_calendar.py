"""Calendar endpoint — Task 5 (+ the minimal task-create path of Task 6) of
the `2026-11-27-jarvis-parc-workspace` plan.

Two layers, same split as test_today.py (repo-level) + test_move_route.py
(route-level):

  1. `TaskRepository.list_appointments` tested DIRECTLY against the real DB
     (range filter + resource derivation + ordering + cross-company
     isolation) -- the route itself has no SQL of its own.
  2. `GET /api/logistics/calendar` tested through the real Flask app
     (date-param defaulting/validation -- real route logic the repo test
     above never exercises).
  3. `POST /api/logistics/tasks` (the minimal create-task path backing the
     Calendar tab's "Programare nouă" dialog) tested through the real Flask
     app -- required-field validation + the cross-tenant vehicle_id guard.

Runs against localhost/defaultdb via the probe in conftest.py; seeds under
the sentinel `company_id=990002` (TEST_COMPANY_ID) and relies on
`logistics_cleanup` to delete those rows before/after each test.

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest jarvis/tests/logistics/test_calendar.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from datetime import date, datetime, time, timedelta

import pytest  # noqa: E402

from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID, get_cursor, get_db, release_db  # noqa: E402

OTHER_COMPANY_ID = 990003  # a second tenant, used only to prove company-scoping

TODAY = date.today()
IN_RANGE_FROM = TODAY - timedelta(days=2)
IN_RANGE_TO = TODAY + timedelta(days=2)


def _at(d, hour=9):
    return datetime.combine(d, time(hour, 0))


@pytest.fixture
def other_company_cleanup():
    """Delete the second-tenant sentinel's vehicle rows (cascades to its
    tasks) before and after the test."""

    def _delete():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_vehicles WHERE company_id = %s', (OTHER_COMPANY_ID,))
            conn.commit()
        finally:
            release_db(conn)

    _delete()
    yield
    _delete()


# ── TaskRepository.list_appointments (repo-level) ───────────────────────

def test_list_appointments_filters_range_and_orders(require_real_db, logistics_cleanup):
    vrepo = LogisticsVehicleRepository()
    trepo = TaskRepository()

    vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9001', 'model': 'Skoda Octavia',
        'etapa_parc': 'În stoc', 'company_id': TEST_COMPANY_ID,
    })

    in_range_late = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Programare RAR',
        'type': 'Programare', 'assignee': 'Logistică',
        'due_at': _at(TODAY, 14), 'company_id': TEST_COMPANY_ID,
    })
    in_range_early = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Recondiționare AAP',
        'type': 'Îngrijire', 'assignee': 'Service',
        'due_at': _at(TODAY, 9), 'company_id': TEST_COMPANY_ID,
    })
    out_of_range_before = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Prea devreme',
        'type': 'Documente', 'assignee': 'Vânzări',
        'due_at': _at(IN_RANGE_FROM - timedelta(days=10)), 'company_id': TEST_COMPANY_ID,
    })
    out_of_range_after = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Prea tarziu',
        'type': 'Predare', 'assignee': 'Vânzări',
        'due_at': _at(IN_RANGE_TO + timedelta(days=10)), 'company_id': TEST_COMPANY_ID,
    })
    no_due_at = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Fara data',
        'type': 'Îngrijire', 'assignee': 'Service',
        'company_id': TEST_COMPANY_ID,  # no due_at -- must never show on the calendar
    })

    appointments = trepo.list_appointments(TEST_COMPANY_ID, IN_RANGE_FROM, IN_RANGE_TO)
    ids = {a['id'] for a in appointments}

    assert ids == {in_range_early['id'], in_range_late['id']}
    assert out_of_range_before['id'] not in ids
    assert out_of_range_after['id'] not in ids
    assert no_due_at['id'] not in ids

    # Ordered by due_at ascending (09:00 before 14:00).
    assert [a['id'] for a in appointments] == [in_range_early['id'], in_range_late['id']]

    early = next(a for a in appointments if a['id'] == in_range_early['id'])
    assert early['title'] == 'Recondiționare AAP'
    assert early['type'] == 'Îngrijire'
    assert early['vehicle_model'] == 'Skoda Octavia'
    assert early['order_ref'] == 'AW-TEST-9001'
    assert early['day'] == TODAY.isoformat()
    assert early['resource'] == 'Service · Îngrijire'


def test_list_appointments_resource_falls_back_to_type_without_assignee(require_real_db, logistics_cleanup):
    vrepo = LogisticsVehicleRepository()
    trepo = TaskRepository()

    vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9010', 'model': 'Seat Leon',
        'etapa_parc': 'În pregătire', 'company_id': TEST_COMPANY_ID,
    })
    task = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Inspectie PDI',
        'type': 'Recepție', 'due_at': _at(TODAY), 'company_id': TEST_COMPANY_ID,
        # no assignee
    })

    appointments = trepo.list_appointments(TEST_COMPANY_ID, IN_RANGE_FROM, IN_RANGE_TO)
    appt = next(a for a in appointments if a['id'] == task['id'])
    assert appt['resource'] == 'Recepție'


def test_list_appointments_cross_company_isolation(require_real_db, logistics_cleanup, other_company_cleanup):
    vrepo = LogisticsVehicleRepository()
    trepo = TaskRepository()

    own_vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9101', 'model': 'Dacia Duster',
        'etapa_parc': 'Expunere', 'company_id': TEST_COMPANY_ID,
    })
    own_task = trepo.create_task({
        'vehicle_id': own_vehicle['id'], 'action': 'Programare proprie',
        'type': 'Programare', 'due_at': _at(TODAY), 'company_id': TEST_COMPANY_ID,
    })

    other_vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9102', 'model': 'VW Golf',
        'etapa_parc': 'Expunere', 'company_id': OTHER_COMPANY_ID,
    })
    trepo.create_task({
        'vehicle_id': other_vehicle['id'], 'action': 'Programare straina',
        'type': 'Programare', 'due_at': _at(TODAY), 'company_id': OTHER_COMPANY_ID,
    })

    appointments = trepo.list_appointments(TEST_COMPANY_ID, IN_RANGE_FROM, IN_RANGE_TO)
    assert {a['id'] for a in appointments} == {own_task['id']}


def test_list_appointments_empty_range_returns_empty_list(require_real_db, logistics_cleanup):
    vrepo = LogisticsVehicleRepository()
    vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9200', 'model': 'Ford Focus',
        'etapa_parc': 'În stoc', 'company_id': TEST_COMPANY_ID,
    })

    trepo = TaskRepository()
    appointments = trepo.list_appointments(TEST_COMPANY_ID, IN_RANGE_FROM, IN_RANGE_TO)
    assert appointments == []


# ── GET /api/logistics/calendar (route-level) ────────────────────────────

class _FakeUser:
    def __init__(self, company_id):
        self.company_id = company_id
        self.name = 'Test Calendar User'
        self.email = 'calendar@example.com'
        self.is_authenticated = True
        # These tests exercise the calendar/create-task business logic, not
        # the permission gate (that's test_permission_gate.py) -- grant
        # access so the real route logic under test is actually reached.
        self.can_access_logistics = True


@pytest.fixture
def app():
    from flask import Flask
    from logistics import logistics_bp

    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True  # @login_required -> no-op
    return flask_app


def _client_as(app, monkeypatch, company_id):
    import logistics.routes.tasks as tasks_routes
    import logistics.routes.vehicles as vehicles_routes

    user = _FakeUser(company_id)
    # calendar.py calls `_user_company_id()` (defined in vehicles.py) fresh
    # on every request, reading vehicles_routes.current_user -- it never
    # imports `current_user` itself, so patching it here on vehicles_routes
    # alone is enough to cover the calendar route too.
    monkeypatch.setattr(vehicles_routes, 'current_user', user)
    monkeypatch.setattr(tasks_routes, 'current_user', user)
    return app.test_client()


def test_calendar_route_defaults_to_current_week_when_params_missing(app, monkeypatch, require_real_db, logistics_cleanup):
    vrepo = LogisticsVehicleRepository()
    trepo = TaskRepository()

    vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9300', 'model': 'Audi A4',
        'etapa_parc': 'În stoc', 'company_id': TEST_COMPANY_ID,
    })
    task = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Programare RAR',
        'type': 'Programare', 'assignee': 'Logistică',
        'due_at': _at(TODAY), 'company_id': TEST_COMPANY_ID,
    })

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.get('/api/logistics/calendar')

    assert r.status_code == 200
    ids = {a['id'] for a in r.get_json()['appointments']}
    assert task['id'] in ids


def test_calendar_route_bad_date_format_returns_400(app, monkeypatch, require_real_db):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.get('/api/logistics/calendar', query_string={'from': 'not-a-date', 'to': '2026-12-01'})
    assert r.status_code == 400
    assert 'error' in r.get_json()


def test_calendar_route_explicit_range_filters_and_scopes_by_company(app, monkeypatch, require_real_db, logistics_cleanup, other_company_cleanup):
    vrepo = LogisticsVehicleRepository()
    trepo = TaskRepository()

    own_vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9301', 'model': 'Audi Q5',
        'etapa_parc': 'În stoc', 'company_id': TEST_COMPANY_ID,
    })
    own_task = trepo.create_task({
        'vehicle_id': own_vehicle['id'], 'action': 'Programare in range',
        'type': 'Programare', 'due_at': _at(TODAY), 'company_id': TEST_COMPANY_ID,
    })
    trepo.create_task({
        'vehicle_id': own_vehicle['id'], 'action': 'Programare out of range',
        'type': 'Programare', 'due_at': _at(TODAY + timedelta(days=30)), 'company_id': TEST_COMPANY_ID,
    })

    other_vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9302', 'model': 'BMW X3',
        'etapa_parc': 'În stoc', 'company_id': OTHER_COMPANY_ID,
    })
    trepo.create_task({
        'vehicle_id': other_vehicle['id'], 'action': 'Programare alta companie',
        'type': 'Programare', 'due_at': _at(TODAY), 'company_id': OTHER_COMPANY_ID,
    })

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.get('/api/logistics/calendar', query_string={
        'from': IN_RANGE_FROM.isoformat(), 'to': IN_RANGE_TO.isoformat(),
    })

    assert r.status_code == 200
    ids = {a['id'] for a in r.get_json()['appointments']}
    assert ids == {own_task['id']}


# ── POST /api/logistics/tasks (route-level, minimal create path) ────────

def test_create_task_route_requires_fields(app, monkeypatch, require_real_db):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/tasks', json={'action': 'X'})
    assert r.status_code == 400


def test_create_task_route_rejects_vehicle_from_other_company(app, monkeypatch, require_real_db, logistics_cleanup, other_company_cleanup):
    vrepo = LogisticsVehicleRepository()
    other_vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9400', 'model': 'Opel Astra',
        'etapa_parc': 'În stoc', 'company_id': OTHER_COMPANY_ID,
    })

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/tasks', json={
        'vehicle_id': other_vehicle['id'], 'action': 'Programare noua',
        'type': 'Programare', 'assignee': 'Logistică', 'due_at': '2026-12-05T10:00:00',
    })
    assert r.status_code == 403

    trepo = TaskRepository()
    tasks = trepo.list_tasks({'vehicle_id': other_vehicle['id']})
    assert tasks == []


def test_create_task_route_over_length_type_returns_400_not_500(app, monkeypatch, require_real_db, logistics_cleanup):
    """Fix B (validation -> 400, not 500): logistics_tasks.type is
    VARCHAR(20) -- a value longer than that must hit psycopg2.DataError and
    be mapped to 400, not an uncaught 500."""
    vrepo = LogisticsVehicleRepository()
    vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9402', 'model': 'Dacia Sandero',
        'etapa_parc': 'În stoc', 'company_id': TEST_COMPANY_ID,
    })

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/tasks', json={
        'vehicle_id': vehicle['id'], 'action': 'Programare noua', 'type': 'X' * 30,
    })
    assert r.status_code == 400
    assert 'error' in r.get_json()


def test_create_task_route_succeeds_for_own_company_vehicle(app, monkeypatch, require_real_db, logistics_cleanup):
    vrepo = LogisticsVehicleRepository()
    vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-9401', 'model': 'Toyota Corolla',
        'etapa_parc': 'În stoc', 'company_id': TEST_COMPANY_ID,
    })

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/tasks', json={
        'vehicle_id': vehicle['id'], 'action': 'Programare noua',
        'type': 'Programare', 'assignee': 'Logistică', 'due_at': '2026-12-05T10:00:00',
    })

    assert r.status_code == 201
    body = r.get_json()['task']
    assert body['action'] == 'Programare noua'
    assert body['type'] == 'Programare'
    assert body['company_id'] == TEST_COMPANY_ID

    trepo = TaskRepository()
    assert trepo.get_task_by_id(body['id']) is not None
