"""Task 8 — ordered accessories (R15): Sales adds the list (Dispo/Logistics/
Service notified); Logistics sets each status; 'Accesoriu nepregătit' notifies
the sales advisor with the ETA; the accessories_check step can't finalize
until every item is 'În mașină'.

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import os
from datetime import date, timedelta

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.accessory_repository import AccessoryRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.services import delivery as delivery_service  # noqa: E402
from logistics.services.moves import MoveError, move_task  # noqa: E402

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


def _client(app, monkeypatch, can_access_logistics=True):
    import logistics.routes.delivery as delivery_routes

    class U:
        company_id = TEST_COMPANY_ID
        can_request_delivery = True
        id = 60
        name = 'U'
        email = 'u@e.com'
        is_authenticated = True
    u = U()
    u.can_access_logistics = can_access_logistics
    monkeypatch.setattr(vehicles_routes, 'current_user', u)
    monkeypatch.setattr(delivery_routes, 'current_user', u)
    return app.test_client()


def _firm_with_accessories(order_ref, names):
    v = _vehicle_repo.create_vehicle({'order_ref': order_ref, 'company_id': TEST_COMPANY_ID,
                                      'etapa_parc': 'În pregătire', 'destinatie': 'Intern'})
    delivery_service.create_delivery_request(
        vehicle_id=v['id'], delivery_date=date.today() + timedelta(days=5),
        sales_user_id=None, requested_by=1, accessories=names, actor='Sales')
    return v['id']


def test_add_accessories_creates_rows(app, monkeypatch, logistics_cleanup):
    v = _vehicle_repo.create_vehicle({'order_ref': 'AW-ACC-01', 'company_id': TEST_COMPANY_ID,
                                      'etapa_parc': 'În pregătire', 'destinatie': 'Intern'})
    delivery_service.create_delivery_request(
        vehicle_id=v['id'], delivery_date=date.today() + timedelta(days=5),
        sales_user_id=None, requested_by=1, accessories=[], actor='Sales')
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/accessories',
                    json={'names': ['Covorașe', 'Plasă portbagaj']})
    assert r.status_code == 201
    items = _accessory_repo.list_for_vehicle(v['id'])
    assert {i['name'] for i in items} == {'Covorașe', 'Plasă portbagaj'}
    assert all(i['status'] == 'Comandat' for i in items)


def test_set_accessory_not_ready_notifies_sales(app, monkeypatch, logistics_cleanup):
    import logistics.services.notifications as notif
    sales_calls = []
    monkeypatch.setattr(notif, 'notify_user', lambda user_id, *a, **k: sales_calls.append(user_id))
    vid = _firm_with_accessories('AW-ACC-02', ['Covorașe'])
    _vehicle_repo.update_vehicle(vid, {'sales_user_id': 99})
    acc = _accessory_repo.list_for_vehicle(vid)[0]

    client = _client(app, monkeypatch)
    r = client.patch(f'/api/logistics/accessories/{acc["id"]}',
                     json={'status': 'Accesoriu nepregătit', 'eta': (date.today() + timedelta(days=3)).isoformat()})
    assert r.status_code == 200
    assert 99 in sales_calls
    assert _accessory_repo.get_by_id(acc['id'])['status'] == 'Accesoriu nepregătit'


def test_accessories_check_requires_all_in_car(require_real_db, logistics_cleanup):
    vid = _firm_with_accessories('AW-ACC-03', ['Covorașe', 'Plasă'])
    check = next(t for t in _task_repo.list_tasks({'vehicle_id': vid})
                 if t.get('flow_step') == 'accessories_check')

    with pytest.raises(MoveError) as excinfo:
        move_task(check['id'], 'Finalizat', {'actor': 'L'})
    assert excinfo.value.code == 'accessories_incomplete'

    for acc in _accessory_repo.list_for_vehicle(vid):
        _accessory_repo.set_status(acc['id'], 'În mașină', checked_by=1)
    moved = move_task(check['id'], 'Finalizat', {'actor': 'L'})
    assert moved['status'] == 'Finalizat'


def test_delivery_request_rejects_foreign_sales_user(app, monkeypatch, logistics_cleanup):
    """Security: sales_user_id in the body must belong to the caller's company
    (IDOR guard)."""
    import logistics.routes.delivery as delivery_routes
    # Caller's own-company user set contains only id 60 (the fake user).
    monkeypatch.setattr(delivery_routes._user_repo, 'list_by_company',
                        lambda company_id: [{'id': 60}])
    v = _vehicle_repo.create_vehicle({'order_ref': 'AW-ACC-04', 'company_id': TEST_COMPANY_ID,
                                      'etapa_parc': 'În pregătire'})
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/delivery-request',
                    json={'delivery_date': (date.today() + timedelta(days=5)).isoformat(),
                          'sales_user_id': 999999})
    assert r.status_code == 403
