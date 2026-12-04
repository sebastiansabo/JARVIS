"""Task 9 — mark ready (R17): POST /api/logistics/vehicles/<id>/ready goes
through readiness.mark_ready (Logistică group only). Each open blocker
rejects; all-closed succeeds and moves the car; a date change after ready
leaves it ready; reopening a blocker drops predare back to Blocat; and
`Pregătit de predare` cannot be set by any writer other than mark_ready.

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
from logistics.repositories.accessory_repository import AccessoryRepository  # noqa: E402
from logistics.repositories.group_repository import GroupRepository  # noqa: E402
from logistics.repositories.location_repository import LocationRepository, PositionRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.services import delivery as delivery_service  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_vehicle_repo = LogisticsVehicleRepository()
_task_repo = TaskRepository()
_accessory_repo = AccessoryRepository()


@pytest.fixture(autouse=True)
def _silence(monkeypatch, require_real_db):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_users', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_group', lambda *a, **k: [])


@pytest.fixture
def app():
    a = Flask(__name__)
    a.register_blueprint(logistics_bp)
    a.config['LOGIN_DISABLED'] = True
    return a


@pytest.fixture
def bay(require_real_db):
    lr, pr = LocationRepository(), PositionRepository()
    s = uuid.uuid4().hex[:8]
    loc = lr.create_location({'name': 'Showroom', 'code': f'TST-MR-{s}', 'company_id': TEST_COMPANY_ID})
    pos = pr.create_position({'location_id': loc['id'], 'code': f'DEL-{s}', 'company_id': TEST_COMPANY_ID})
    try:
        yield pos
    finally:
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_positions WHERE id = %s', (pos['id'],))
            cur.execute('DELETE FROM logistics_locations WHERE id = %s', (loc['id'],))
            conn.commit()
        finally:
            release_db(conn)


def _client(app, monkeypatch, user_id=70):
    import logistics.routes.delivery as delivery_routes

    class U:
        def __init__(self):
            self.company_id = TEST_COMPANY_ID
            self.can_access_logistics = True
            self.can_request_delivery = True
            self.id = user_id
            self.name = 'Logistician'
            self.email = 'l@e.com'
            self.is_authenticated = True
    u = U()
    monkeypatch.setattr(vehicles_routes, 'current_user', u)
    monkeypatch.setattr(delivery_routes, 'current_user', u)
    return app.test_client()


def _ready_vehicle(order_ref):
    """A vehicle with every blocker closed: firm request, prep steps Finalizat,
    its one accessory in the car, no open repair."""
    v = _vehicle_repo.create_vehicle({'order_ref': order_ref, 'company_id': TEST_COMPANY_ID,
                                      'etapa_parc': 'În pregătire', 'destinatie': 'Intern'})
    delivery_service.create_delivery_request(
        vehicle_id=v['id'], delivery_date=date.today() + timedelta(days=5),
        sales_user_id=None, requested_by=1, accessories=['Covorașe'], actor='Sales')
    for t in _task_repo.list_tasks({'vehicle_id': v['id']}):
        if t.get('flow_step') in ('tech_check', 'cosmetic', 'plates'):
            _task_repo.update_task(t['id'], {'status': 'Finalizat'})
    for acc in _accessory_repo.list_for_vehicle(v['id']):
        _accessory_repo.set_status(acc['id'], 'În mașină', checked_by=1)
    return v['id']


def test_ready_rejected_with_blocker_list(app, monkeypatch, bay, logistics_cleanup):
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Logistică', [70])
    v = _vehicle_repo.create_vehicle({'order_ref': 'AW-MR-01', 'company_id': TEST_COMPANY_ID,
                                      'etapa_parc': 'În pregătire', 'destinatie': 'Intern'})  # no request
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/ready', json={'position_id': bay['id']})
    assert r.status_code == 400
    body = r.get_json()
    assert body['error'] == 'not_ready'
    assert any(b['kind'] == 'fara_solicitare' for b in body['blockers'])


def test_ready_requires_logistica_group(app, monkeypatch, bay, logistics_cleanup):
    vid = _ready_vehicle('AW-MR-02')  # all green
    client = _client(app, monkeypatch, user_id=71)  # not in Logistică group
    r = client.post(f'/api/logistics/vehicles/{vid}/ready', json={'position_id': bay['id']})
    assert r.status_code == 403


def test_ready_succeeds_when_all_closed(app, monkeypatch, bay, logistics_cleanup):
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Logistică', [70])
    vid = _ready_vehicle('AW-MR-03')
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{vid}/ready', json={'position_id': bay['id']})
    assert r.status_code == 200
    v = _vehicle_repo.get_vehicle_by_id(vid)
    assert v['predare'] == 'Pregătit de predare'
    assert v['position_id'] == bay['id']


def test_date_change_after_ready_keeps_it(app, monkeypatch, bay, logistics_cleanup):
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Logistică', [70])
    vid = _ready_vehicle('AW-MR-04')
    client = _client(app, monkeypatch)
    client.post(f'/api/logistics/vehicles/{vid}/ready', json={'position_id': bay['id']})
    assert _vehicle_repo.get_vehicle_by_id(vid)['predare'] == 'Pregătit de predare'

    delivery_service.change_delivery_date(vid, date.today() + timedelta(days=9), 'client', 'Sales')
    assert _vehicle_repo.get_vehicle_by_id(vid)['predare'] == 'Pregătit de predare'


def test_reopening_blocker_drops_to_blocat(app, monkeypatch, bay, logistics_cleanup):
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Logistică', [70])
    vid = _ready_vehicle('AW-MR-05')
    client = _client(app, monkeypatch)
    client.post(f'/api/logistics/vehicles/{vid}/ready', json={'position_id': bay['id']})
    assert _vehicle_repo.get_vehicle_by_id(vid)['predare'] == 'Pregătit de predare'

    acc = _accessory_repo.list_for_vehicle(vid)[0]
    delivery_service.set_accessory_status(acc['id'], 'Accesoriu nepregătit', eta=None,
                                          checked_by=1, actor='L')
    assert _vehicle_repo.get_vehicle_by_id(vid)['predare'] == 'Blocat'


def test_predare_ready_cannot_be_set_outside_mark_ready(require_real_db, logistics_cleanup):
    v = _vehicle_repo.create_vehicle({'order_ref': 'AW-MR-06', 'company_id': TEST_COMPANY_ID})
    with pytest.raises(ValueError):
        _vehicle_repo.update_vehicle(v['id'], {'predare': 'Pregătit de predare'})
