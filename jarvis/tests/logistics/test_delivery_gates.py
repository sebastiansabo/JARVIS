"""Task 8 — delivery preparation gates (R12/R13/R14): cosmetics can't start
before the technical check passes (dependency gate); the technical check
failure blocks with Service + notifies sales; plates can't finalize without
both documents and a warranty date; the warranty date is Dispo-only and is the
single plates date.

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
from logistics.repositories.delivery_request_repository import DeliveryRequestRepository  # noqa: E402
from logistics.repositories.document_repository import LogisticsDocumentRepository  # noqa: E402
from logistics.repositories.group_repository import GroupRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.services import delivery as delivery_service  # noqa: E402
from logistics.services import readiness  # noqa: E402
from logistics.services.moves import MoveError, move_task  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_vehicle_repo = LogisticsVehicleRepository()
_task_repo = TaskRepository()
_request_repo = DeliveryRequestRepository()
_doc_repo = LogisticsDocumentRepository()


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


def _firm(order_ref, sales_user_id=None):
    v = _vehicle_repo.create_vehicle({'order_ref': order_ref, 'company_id': TEST_COMPANY_ID,
                                      'etapa_parc': 'În pregătire', 'destinatie': 'Intern'})
    delivery_service.create_delivery_request(
        vehicle_id=v['id'], delivery_date=date.today() + timedelta(days=5),
        sales_user_id=sales_user_id, requested_by=1, accessories=[], actor='Sales')
    steps = {t['flow_step']: t for t in _task_repo.list_tasks({'vehicle_id': v['id']})}
    return v['id'], steps


def test_cosmetic_blocked_until_tech_check_done(require_real_db, logistics_cleanup):
    vid, steps = _firm('AW-DG-01')
    with pytest.raises(MoveError) as excinfo:
        move_task(steps['cosmetic']['id'], 'În lucru', {'actor': 'L'})
    assert excinfo.value.code == 'step_dependency_open'

    move_task(steps['tech_check']['id'], 'Finalizat', {'actor': 'S'})
    # now cosmetics may proceed
    moved = move_task(steps['cosmetic']['id'], 'În lucru', {'actor': 'L'})
    assert moved['status'] == 'În lucru'


def test_tech_check_failure_blocks_and_notifies_sales(require_real_db, logistics_cleanup, monkeypatch):
    import logistics.services.notifications as notif
    sales_calls = []
    monkeypatch.setattr(notif, 'notify_user', lambda user_id, *a, **k: sales_calls.append(user_id))
    vid, steps = _firm('AW-DG-02', sales_user_id=88)

    eta = (date.today() + timedelta(days=1)).isoformat()
    moved = move_task(steps['tech_check']['id'], 'Blocat',
                      {'block': {'responsible': 'Service', 'next_action': 'Înlocuire senzor'},
                       'eta': eta, 'actor': 'S'})
    assert moved['status'] == 'Blocat'
    assert 88 in sales_calls
    # tehnic blocker still open until the check passes
    assert 'tehnic' in {b['kind'] for b in readiness.evaluate(vid)['blockers']}

    # re-verify: back to work, then finalize -> tehnic clears
    move_task(steps['tech_check']['id'], 'În lucru', {'actor': 'S'})
    move_task(steps['tech_check']['id'], 'Finalizat', {'actor': 'S'})
    assert 'tehnic' not in {b['kind'] for b in readiness.evaluate(vid)['blockers']}


def test_plates_blocked_without_docs_and_warranty(require_real_db, logistics_cleanup):
    vid, steps = _firm('AW-DG-03')
    with pytest.raises(MoveError) as excinfo:
        move_task(steps['plates']['id'], 'Finalizat', {'actor': 'L'})
    assert excinfo.value.code == 'plates_blocked'
    assert 'numere' in {b['kind'] for b in readiness.evaluate(vid)['blockers']}

    # link both documents + set warranty, then plates can finalize
    fiscal = _doc_repo.create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID,
                               'document_type': 'certificat_fiscal', 'title': 'CF', 'file_url': 'cf.pdf'})
    insurance = _doc_repo.create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID,
                                  'document_type': 'asigurare', 'title': 'RCA', 'file_url': 'rca.pdf'})
    req = _request_repo.get_active(vid)
    _request_repo.update(req['id'], {
        'warranty_start_date': date.today() + timedelta(days=5),
        'fiscal_cert_document_id': fiscal['id'], 'insurance_document_id': insurance['id']})

    moved = move_task(steps['plates']['id'], 'Finalizat', {'actor': 'L'})
    assert moved['status'] == 'Finalizat'


def _client(app, monkeypatch, user_id, can_access_logistics=True):
    import logistics.routes.delivery as delivery_routes

    class U:
        def __init__(self):
            self.company_id = TEST_COMPANY_ID
            self.can_access_logistics = can_access_logistics
            self.can_request_delivery = True
            self.id = user_id
            self.name = 'U'
            self.email = 'u@e.com'
            self.is_authenticated = True
    u = U()
    monkeypatch.setattr(vehicles_routes, 'current_user', u)
    monkeypatch.setattr(delivery_routes, 'current_user', u)
    return app.test_client()


def test_warranty_is_dispo_only_and_single_date(app, require_real_db, logistics_cleanup, monkeypatch):
    vid, _ = _firm('AW-DG-04')

    # Not a Dispo member -> 403
    client = _client(app, monkeypatch, user_id=111)
    r = client.patch(f'/api/logistics/vehicles/{vid}/delivery-request/warranty',
                     json={'warranty_start_date': (date.today() + timedelta(days=7)).isoformat()})
    assert r.status_code == 403

    # Dispo member -> 200, one date on the request (no separate plates date field)
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Dispo', [222])
    client2 = _client(app, monkeypatch, user_id=222)
    r2 = client2.patch(f'/api/logistics/vehicles/{vid}/delivery-request/warranty',
                       json={'warranty_start_date': (date.today() + timedelta(days=7)).isoformat()})
    assert r2.status_code == 200
    req = _request_repo.get_active(vid)
    assert str(req['warranty_start_date']).startswith((date.today() + timedelta(days=7)).isoformat())
    assert 'plates_date' not in req  # the warranty date IS the plates date
