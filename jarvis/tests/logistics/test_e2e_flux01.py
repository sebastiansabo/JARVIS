"""Task 13 — Flux 01 end-to-end, driven through the public HTTP routes.

One scenario per documented path, each driving the real blueprint routes
(intake feed, reception/move, delivery request/gates, mark-ready, missing,
unmatched) — the route→service→repo composition, not the services in
isolation (those are covered per-task in test_delivery_gates / test_accessories
/ test_damage_flow / test_mark_ready / test_missing_at_unload).

Harness: the logistics blueprint on a LOGIN_DISABLED app with `current_user`
patched to a fake user who belongs to every Parc group (so one actor can drive
Logistică/Service/Dispo gates), plus the intake shared-secret. The signed-CMR
document is seeded via the repo (a precondition, same as test_acceptance.py);
every state transition goes through a route.

Paths covered here (plan Task 13):
  - clean car: feed → reception → delivery request → prep done → Pregătit;
  - damaged car: reception "Cu daună" → claim → repair closed → ready;
  - unmatched VIN merged by a later feed event;
  - missing car at unload;
  - failed technical check then re-verified;
  - missing fiscal certificate blocks plates (numere);
  - accessory not ready + a date change that leaves the blocker open.

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import uuid  # noqa: E402
from datetime import date, timedelta  # noqa: E402

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_cursor, get_db, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
import logistics.routes.tasks as tasks_routes  # noqa: E402
import logistics.routes.delivery as delivery_routes  # noqa: E402
import logistics.routes.reception as reception_routes  # noqa: E402
from logistics.repositories.document_repository import LogisticsDocumentRepository  # noqa: E402
from logistics.repositories.group_repository import GroupRepository  # noqa: E402
from logistics.repositories.location_repository import LocationRepository, PositionRepository  # noqa: E402
from logistics.repositories.outbound_event_repository import OutboundEventRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_USER_ID = 905
_task_repo = TaskRepository()
_vehicle_repo = LogisticsVehicleRepository()
_doc_repo = LogisticsDocumentRepository()
_outbound_repo = OutboundEventRepository()


class _FakeUser:
    def __init__(self):
        self.id = _USER_ID
        self.company_id = TEST_COMPANY_ID
        self.name = 'E2E Operator'
        self.email = 'e2e@example.com'
        self.is_authenticated = True
        self.can_access_logistics = True
        self.can_request_delivery = True
        self.can_access_settings = False


@pytest.fixture(autouse=True)
def _silence(monkeypatch, require_real_db):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_users', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_group', lambda *a, **k: [])


@pytest.fixture
def client(monkeypatch):
    app = Flask(__name__)
    app.register_blueprint(logistics_bp)
    app.config['TESTING'] = True
    app.config['LOGIN_DISABLED'] = True
    user = _FakeUser()
    for mod in (vehicles_routes, tasks_routes, delivery_routes, reception_routes):
        monkeypatch.setattr(mod, 'current_user', user, raising=False)
    monkeypatch.setenv('LOGISTICS_INTAKE_SECRET', 'e2e-secret')
    # One actor in every group drives all the role-gated transitions.
    for group in ('Logistică', 'Service', 'Dispo', 'Vânzări'):
        GroupRepository().replace_members(TEST_COMPANY_ID, group, [_USER_ID])
    return app.test_client()


@pytest.fixture
def bay(require_real_db):
    lr, pr = LocationRepository(), PositionRepository()
    s = uuid.uuid4().hex[:8]
    loc = lr.create_location({'name': 'Showroom', 'code': f'TST-E2E-{s}', 'company_id': TEST_COMPANY_ID})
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


_HDR = {'X-Intake-Secret': 'e2e-secret'}


# ── route helpers ────────────────────────────────────────────────────────────

def _feed(client, order_ref, vin, eta='2026-12-20T09:00:00'):
    """Feed a Transport-in-derulare event → in-transit vehicle + Recepție task."""
    r = client.post('/api/logistics/intake/events', headers=_HDR, json={
        'order_ref': order_ref, 'code': 'Transport in derulare', 'event_ts': 1000,
        'payload': {'company_id': TEST_COMPANY_ID, 'destinatie': 'Intern', 'vin': vin, 'eta': eta},
    })
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    return body['vehicle_id'], body['task_id']


def _seed_cmr(vehicle_id):
    return _doc_repo.create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                             'document_type': 'cmr', 'title': 'CMR', 'file_url': 'cmr.pdf'})['id']


def _confirm_reception(client, task_id, vehicle_id, bay, condition='Bună', has_damage=False):
    cmr_id = _seed_cmr(vehicle_id)
    r = client.post(f'/api/logistics/tasks/{task_id}/move', json={
        'to_status': 'Finalizat',
        'reception': {
            'vin': 'WVWZZZ1KZAW0{:05d}'.format(vehicle_id % 100000)[:17],
            'location_id': bay['location_id'], 'position_id': bay['id'],
            'keys': 2, 'condition': condition,
            'cmr_document_id': cmr_id,
            'checklist': [{'item': 'Verificare exterior', 'done': True}],
            'has_damage': has_damage,
        },
    })
    return r


def _delivery_request(client, vehicle_id, days=5, accessories=None):
    return client.post(f'/api/logistics/vehicles/{vehicle_id}/delivery-request', json={
        'delivery_date': (date.today() + timedelta(days=days)).isoformat(),
        'accessories': accessories or [],
    })


def _finalize_step(client, vehicle_id, flow_step):
    task = _task_repo.get_by_flow_step(vehicle_id, flow_step)
    assert task is not None, f'no task for step {flow_step}'
    return client.post(f'/api/logistics/tasks/{task["id"]}/move', json={'to_status': 'Finalizat'})


def _link_plates_docs(client, vehicle_id):
    """Satisfy the plates gate (Task 8): a warranty date (Dispo) + both the
    fiscal certificate and insurance linked onto the request."""
    fiscal = _doc_repo.create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                               'document_type': 'certificat_fiscal', 'title': 'CF', 'file_url': 'cf.pdf'})['id']
    insurance = _doc_repo.create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                                  'document_type': 'asigurare', 'title': 'RCA', 'file_url': 'rca.pdf'})['id']
    client.patch(f'/api/logistics/vehicles/{vehicle_id}/delivery-request/warranty',
                 json={'warranty_start_date': (date.today() + timedelta(days=5)).isoformat()})
    client.patch(f'/api/logistics/vehicles/{vehicle_id}/delivery-request/documents',
                 json={'fiscal_cert_document_id': fiscal, 'insurance_document_id': insurance})


def _finalize_prep(client, vehicle_id):
    """Drive tech_check → cosmetic → plates to Finalizat through the move route
    (plates needs the warranty + documents first)."""
    _link_plates_docs(client, vehicle_id)
    for step in ('tech_check', 'cosmetic', 'plates'):
        r = _finalize_step(client, vehicle_id, step)
        assert r.status_code == 200, (step, r.get_json())


def _mark_ready(client, vehicle_id, bay):
    return client.post(f'/api/logistics/vehicles/{vehicle_id}/ready', json={'position_id': bay['id']})


def _predare(vehicle_id):
    return _vehicle_repo.get_vehicle_by_id(vehicle_id)['predare']


# ── scenarios ────────────────────────────────────────────────────────────────

def test_e2e_clean_car_feed_to_pregatit(client, bay, logistics_cleanup):
    vid, task_id = _feed(client, 'AW-E2E-CLEAN', 'VINCLEAN000000001')
    assert _confirm_reception(client, task_id, vid, bay).status_code == 200

    assert _delivery_request(client, vid).status_code == 201
    _finalize_prep(client, vid)

    r = _mark_ready(client, vid, bay)
    assert r.status_code == 200, r.get_json()
    assert _predare(vid) == 'Pregătit de predare'
    # Reception enqueued a 'Livrat dealer' outbound for jarvis-alpha to pull.
    codes = {e['code'] for e in _outbound_repo.list_after(TEST_COMPANY_ID, 0, 100)}
    assert 'Livrat dealer' in codes


def test_e2e_damaged_car_repair_then_ready(client, bay, logistics_cleanup):
    vid, task_id = _feed(client, 'AW-E2E-DMG', 'VINDMG0000000001')
    # Received with a CMR damage: reception opens a damage_repair + claim task,
    # and the car can't be ready while the repair is open.
    from logistics.repositories.damage_repository import DamageRepository
    from logistics.repositories.photo_repository import PhotoRepository
    dmg = DamageRepository().create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID, 'zone': 'ușă',
                                     'source': 'Daună CMR', 'repair_status': 'Deschisă', 'claim_status': 'De trimis'})
    # A CMR damage needs an overview + a detail photo before reception (R5).
    for kind in ('ansamblu', 'detaliu'):
        PhotoRepository().create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID,
                                  'url': f'logistics/vehicles/{vid}/{kind}.jpg', 'damage_id': dmg['id']})
    assert _confirm_reception(client, task_id, vid, bay, condition='Cu daună', has_damage=True).status_code == 200

    # A provisional delivery request is allowed while the repair is open.
    assert _delivery_request(client, vid).status_code == 201
    assert _mark_ready(client, vid, bay).status_code == 400  # reparatie blocks

    # Service closes the repair through the damage_repair task's gate.
    repair = _task_repo.get_by_flow_step(vid, 'damage_repair')
    assert repair is not None
    assert client.post(f'/api/logistics/tasks/{repair["id"]}/move', json={'to_status': 'Finalizat'}).status_code == 200

    # Repair closed converts the provisional request to firm (prep tasks exist).
    _finalize_prep(client, vid)
    assert _mark_ready(client, vid, bay).status_code == 200
    assert _predare(vid) == 'Pregătit de predare'


def test_e2e_unmatched_vin_merged_by_feed(client, logistics_cleanup):
    vin = 'VINUNMATCHED00001'
    r = client.post('/api/logistics/reception/unmatched', json={'vin': vin, 'note': 'fără comandă'})
    assert r.status_code == 201
    placeholder = r.get_json()['vehicle']
    assert placeholder['association_status'] == 'În clarificare'

    # A later feed event carrying the same VIN resolves the placeholder.
    client.post('/api/logistics/intake/events', headers=_HDR, json={
        'order_ref': 'AW-E2E-MERGE', 'code': 'Transport in derulare', 'event_ts': 2000,
        'payload': {'company_id': TEST_COMPANY_ID, 'destinatie': 'Intern', 'vin': vin},
    })
    rows = _vehicle_repo.list_vehicles({'company_id': TEST_COMPANY_ID, 'q': vin})
    assert len(rows) == 1  # merged, not duplicated
    assert rows[0]['association_status'] == 'Asociat'


def test_e2e_missing_car_at_unload(client, logistics_cleanup):
    vid, task_id = _feed(client, 'AW-E2E-MISS', 'VINMISS000000001')
    r = client.post(f'/api/logistics/tasks/{task_id}/missing', json={
        'responsible': 'Dispo', 'next_action': 'Clarifică la Curtici',
    })
    assert r.status_code == 200, r.get_json()
    assert _task_repo.get_task_by_id(task_id)['status'] == 'Blocat'


def test_e2e_failed_tech_check_then_reverified(client, bay, logistics_cleanup):
    vid, task_id = _feed(client, 'AW-E2E-TECH', 'VINTECH000000001')
    assert _confirm_reception(client, task_id, vid, bay).status_code == 200
    assert _delivery_request(client, vid).status_code == 201

    tech = _task_repo.get_by_flow_step(vid, 'tech_check')
    # Tech check fails → Blocat with the problem + ETA.
    blocked = client.post(f'/api/logistics/tasks/{tech["id"]}/move', json={
        'to_status': 'Blocat', 'block': {'responsible': 'Service', 'next_action': 'Înlocuire senzor'},
        'eta': '2026-12-18T10:00:00',
    })
    assert blocked.status_code == 200
    assert _mark_ready(client, vid, bay).status_code == 400  # tehnic blocks

    # Re-verified: back to De făcut, then the whole prep chain to Finalizat.
    client.post(f'/api/logistics/tasks/{tech["id"]}/move', json={'to_status': 'De făcut'})
    _finalize_prep(client, vid)
    assert _mark_ready(client, vid, bay).status_code == 200


def test_e2e_missing_fiscal_certificate_blocks_plates(client, bay, logistics_cleanup):
    vid, task_id = _feed(client, 'AW-E2E-FISC', 'VINFISC000000001')
    assert _confirm_reception(client, task_id, vid, bay).status_code == 200
    assert _delivery_request(client, vid).status_code == 201

    # Dispo sets the warranty date, but no fiscal certificate / insurance linked.
    assert client.patch(f'/api/logistics/vehicles/{vid}/delivery-request/warranty',
                        json={'warranty_start_date': (date.today() + timedelta(days=5)).isoformat()}).status_code == 200
    # Plates → Finalizat is blocked without both documents.
    plates = _task_repo.get_by_flow_step(vid, 'plates')
    blocked = client.post(f'/api/logistics/tasks/{plates["id"]}/move', json={'to_status': 'Finalizat'})
    assert blocked.status_code == 400
    assert blocked.get_json()['error'] == 'plates_blocked'


def test_e2e_accessory_not_ready_date_change_keeps_blocker(client, bay, logistics_cleanup):
    vid, task_id = _feed(client, 'AW-E2E-ACC', 'VINACC0000000001')
    assert _confirm_reception(client, task_id, vid, bay).status_code == 200
    assert _delivery_request(client, vid, accessories=['Covorașe']).status_code == 201

    from logistics.repositories.accessory_repository import AccessoryRepository
    acc = AccessoryRepository().list_for_vehicle(vid)[0]
    assert client.patch(f'/api/logistics/accessories/{acc["id"]}',
                        json={'status': 'Accesoriu nepregătit'}).status_code == 200
    # tech/cosmetic/plates done, but the accessory isn't → accesoriu blocks ready.
    _finalize_prep(client, vid)
    before = _mark_ready(client, vid, bay)
    assert before.status_code == 400
    assert any(b['kind'] == 'accesoriu' for b in before.get_json()['blockers'])

    # A date change must NOT clear the blocker.
    assert client.patch(f'/api/logistics/vehicles/{vid}/delivery-request/date', json={
        'delivery_date': (date.today() + timedelta(days=9)).isoformat(), 'reason': 'client',
    }).status_code == 200
    after = _mark_ready(client, vid, bay)
    assert after.status_code == 400
    assert any(b['kind'] == 'accesoriu' for b in after.get_json()['blockers'])
