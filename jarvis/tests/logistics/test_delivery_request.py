"""Task 7 — delivery request (R10/R11/R16): Sales requests preparation; a
sub-2-day notice only WARNS (never rejects); an open repair stores the request
as provisional (no prep tasks until the repair closes); a firm request spins
up the prep tasks; and a date change never clears a blocker or a task status.

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import os
import uuid
from datetime import date, timedelta

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_cursor, get_db, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.damage_repository import DamageRepository  # noqa: E402
from logistics.repositories.delivery_request_repository import DeliveryRequestRepository  # noqa: E402
from logistics.repositories.group_repository import GroupRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.services import readiness  # noqa: E402
from logistics.services.moves import move_task  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_vehicle_repo = LogisticsVehicleRepository()
_request_repo = DeliveryRequestRepository()
_task_repo = TaskRepository()


class _FakeUser:
    def __init__(self, company_id=TEST_COMPANY_ID, can_access_logistics=True, can_request_delivery=True):
        self.company_id = company_id
        self.can_access_logistics = can_access_logistics
        self.can_request_delivery = can_request_delivery
        self.id = 50
        self.name = 'Vânzător'
        self.email = 's@example.com'
        self.is_authenticated = True


@pytest.fixture
def app():
    a = Flask(__name__)
    a.register_blueprint(logistics_bp)
    a.config['LOGIN_DISABLED'] = True
    return a


@pytest.fixture(autouse=True)
def _silence_notifications(monkeypatch, require_real_db):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_users', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_group', lambda *a, **k: [])


def _client(app, monkeypatch, **flags):
    import logistics.routes.delivery as delivery_routes
    user = _FakeUser(**flags)
    monkeypatch.setattr(vehicles_routes, 'current_user', user)
    monkeypatch.setattr(delivery_routes, 'current_user', user)
    return app.test_client()


def _received_vehicle(order_ref):
    return _vehicle_repo.create_vehicle({'order_ref': order_ref, 'company_id': TEST_COMPANY_ID,
                                         'etapa_parc': 'În pregătire', 'destinatie': 'Intern'})


def test_same_day_request_warns_but_is_accepted(app, monkeypatch, logistics_cleanup):
    v = _received_vehicle('AW-DR-01')
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                    json={'delivery_date': date.today().isoformat()})
    assert r.status_code == 201
    body = r.get_json()
    assert 'delivery_notice_short' in body['warnings']
    assert _request_repo.get_active(v['id'])['short_notice'] is True


def test_get_delivery_detail_returns_request_blockers_accessories(app, monkeypatch, logistics_cleanup):
    v = _received_vehicle('AW-DR-GET')
    client = _client(app, monkeypatch)
    client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                json={'delivery_date': (date.today() + timedelta(days=5)).isoformat(),
                      'accessories': ['Covorașe']})
    r = client.get(f'/api/logistics/vehicles/{v["id"]}/delivery')
    assert r.status_code == 200
    body = r.get_json()
    assert body['request'] is not None
    assert isinstance(body['blockers'], list)
    assert {a['name'] for a in body['accessories']} == {'Covorașe'}


def test_get_delivery_detail_exposes_is_dispo_for_the_warranty_editor(app, monkeypatch, logistics_cleanup):
    """The Livrare surface renders the warranty date editable only for Dispo
    (R12) — the detail payload carries `is_dispo` so the UI can gate it."""
    v = _received_vehicle('AW-DR-DISPO')
    client = _client(app, monkeypatch)
    client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                json={'delivery_date': (date.today() + timedelta(days=5)).isoformat()})

    # Not in the Dispo group → is_dispo False.
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Dispo', [])
    assert client.get(f'/api/logistics/vehicles/{v["id"]}/delivery').get_json()['is_dispo'] is False

    # In the Dispo group (the fake user's id is 50) → is_dispo True.
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Dispo', [50])
    assert client.get(f'/api/logistics/vehicles/{v["id"]}/delivery').get_json()['is_dispo'] is True


def test_future_request_no_warning(app, monkeypatch, logistics_cleanup):
    v = _received_vehicle('AW-DR-02')
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                    json={'delivery_date': (date.today() + timedelta(days=5)).isoformat()})
    assert r.status_code == 201
    assert r.get_json()['warnings'] == []
    assert _request_repo.get_active(v['id'])['short_notice'] is False


def test_request_requires_received_car(app, monkeypatch, logistics_cleanup):
    v = _vehicle_repo.create_vehicle({'order_ref': 'AW-DR-03', 'company_id': TEST_COMPANY_ID,
                                      'etapa_parc': 'În tranzit'})
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                    json={'delivery_date': (date.today() + timedelta(days=5)).isoformat()})
    assert r.status_code == 400
    assert r.get_json()['error'] == 'delivery_requires_received'


def test_firm_request_creates_prep_tasks_and_sets_sales(app, monkeypatch, logistics_cleanup):
    v = _received_vehicle('AW-DR-04')
    # sales_user_id must be an own-company user (IDOR guard) — stub the set.
    import logistics.routes.delivery as delivery_routes
    monkeypatch.setattr(delivery_routes._user_repo, 'list_by_company', lambda company_id: [{'id': 77}])
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                    json={'delivery_date': (date.today() + timedelta(days=5)).isoformat(),
                          'sales_user_id': 77, 'accessories': ['Covorașe']})
    assert r.status_code == 201
    steps = {t['flow_step'] for t in _task_repo.list_tasks({'vehicle_id': v['id']})}
    assert {'tech_check', 'cosmetic', 'plates', 'accessories_check'} <= steps
    assert _vehicle_repo.get_vehicle_by_id(v['id'])['sales_user_id'] == 77
    assert _request_repo.get_active(v['id'])['provisional'] is False


def test_open_repair_makes_request_provisional_without_tasks(app, monkeypatch, logistics_cleanup):
    v = _received_vehicle('AW-DR-05')
    DamageRepository().create({'vehicle_id': v['id'], 'company_id': TEST_COMPANY_ID,
                               'zone': 'x', 'source': 'Daună CMR', 'repair_status': 'Deschisă'})
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                    json={'delivery_date': (date.today() + timedelta(days=5)).isoformat()})
    assert r.status_code == 201
    assert _request_repo.get_active(v['id'])['provisional'] is True
    steps = {t['flow_step'] for t in _task_repo.list_tasks({'vehicle_id': v['id']})}
    assert 'tech_check' not in steps  # no prep tasks while the repair is open


def test_date_change_keeps_blockers_and_task_statuses(app, monkeypatch, logistics_cleanup):
    v = _received_vehicle('AW-DR-06')
    client = _client(app, monkeypatch)
    client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                json={'delivery_date': (date.today() + timedelta(days=5)).isoformat()})

    before_blockers = {b['kind'] for b in readiness.evaluate(v['id'])['blockers']}
    before_statuses = {t['flow_step']: t['status'] for t in _task_repo.list_tasks({'vehicle_id': v['id']})}

    r = client.patch(f'/api/logistics/vehicles/{v["id"]}/delivery-request/date',
                     json={'delivery_date': date.today().isoformat(), 'reason': 'client indisponibil'})
    assert r.status_code == 200
    assert 'delivery_notice_short' in r.get_json()['warnings']  # now inside 2 days

    after_blockers = {b['kind'] for b in readiness.evaluate(v['id'])['blockers']}
    after_statuses = {t['flow_step']: t['status'] for t in _task_repo.list_tasks({'vehicle_id': v['id']})}
    assert before_blockers == after_blockers      # a date change NEVER clears a blocker
    assert before_statuses == after_statuses      # nor changes a task status


def test_repair_close_converts_provisional_to_firm(app, monkeypatch, logistics_cleanup):
    v = _received_vehicle('AW-DR-07')
    DamageRepository().create({'vehicle_id': v['id'], 'company_id': TEST_COMPANY_ID,
                               'zone': 'x', 'source': 'Daună CMR', 'repair_status': 'Deschisă'})
    repair_task = _task_repo.create_task({'vehicle_id': v['id'], 'company_id': TEST_COMPANY_ID,
                                          'action': 'Reparație', 'type': 'Programare',
                                          'flow_step': 'damage_repair'})
    client = _client(app, monkeypatch)
    client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                json={'delivery_date': (date.today() + timedelta(days=5)).isoformat()})
    assert _request_repo.get_active(v['id'])['provisional'] is True

    GroupRepository().replace_members(TEST_COMPANY_ID, 'Service', [900])
    move_task(repair_task['id'], 'Finalizat', {'actor': 'Mechanic', 'actor_user_id': 900})

    req = _request_repo.get_active(v['id'])
    assert req['provisional'] is False
    steps = {t['flow_step'] for t in _task_repo.list_tasks({'vehicle_id': v['id']})}
    assert 'tech_check' in steps
