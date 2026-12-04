"""Task 5 — outbound events Parc exposes for jarvis-alpha to pull (R6). A
confirmed reception enqueues a 'Livrat dealer' event; GET lists events after a
cursor (shared-secret, company-scoped); POST ack marks them delivered. An
unmatched ('în clarificare') reception enqueues ONLY once associated.

DB-backed via the shared logistics conftest; seeds under company_id=990002.
The GET/ack routes are the server-to-server shared-secret surface (NOT
browser-gated) — exercised with the explicit dev/test unauth bypass.
"""
import os
import uuid

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_cursor, get_db, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
from logistics.repositories.dispo_status_repository import DispoStatusRepository  # noqa: E402
from logistics.repositories.document_repository import LogisticsDocumentRepository  # noqa: E402
from logistics.repositories.location_repository import LocationRepository, PositionRepository  # noqa: E402
from logistics.repositories.outbound_event_repository import OutboundEventRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.services.intake import apply_event  # noqa: E402
from logistics.services.moves import move_task  # noqa: E402
from logistics.services import reception as reception_service  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

OTHER_COMPANY_ID = 990003


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    return flask_app


@pytest.fixture
def bay(require_real_db):
    lr, pr = LocationRepository(), PositionRepository()
    s = uuid.uuid4().hex[:8]
    loc = lr.create_location({'name': 'Y', 'code': f'TST-OB-{s}', 'company_id': TEST_COMPANY_ID})
    pos = pr.create_position({'location_id': loc['id'], 'code': f'A-OB-{s}', 'company_id': TEST_COMPANY_ID})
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


@pytest.fixture
def outbound_cleanup(require_real_db):
    def _wipe():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_outbound_events WHERE company_id IN (%s, %s)',
                        (TEST_COMPANY_ID, OTHER_COMPANY_ID))
            conn.commit()
        finally:
            release_db(conn)
    _wipe()
    yield
    _wipe()


def _confirm_clean_reception(bay, order_ref, vin):
    created = apply_event({'order_ref': order_ref, 'code': 'Transport in derulare', 'event_ts': 1000,
                           'payload': {'company_id': TEST_COMPANY_ID, 'vin': vin, 'destinatie': 'Intern'}})
    vid = created['vehicle_id']
    task = TaskRepository().get_open_reception_task(vid)
    cmr = LogisticsDocumentRepository().create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID,
                                                'document_type': 'cmr', 'title': 'CMR', 'file_url': 'k.pdf'})
    move_task(task['id'], 'Finalizat', {'reception': {
        'vin': vin, 'location_id': bay['location_id'], 'position_id': bay['id'],
        'keys': 2, 'condition': 'Bună', 'cmr_document_id': cmr['id'],
        'checklist': [{'item': 'ext', 'done': True}], 'has_damage': False}})
    return vid


# ── enqueue on reception confirm ───────────────────────────────────────────

def test_reception_confirm_enqueues_livrat_dealer(require_real_db, bay, outbound_cleanup, logistics_cleanup):
    _confirm_clean_reception(bay, 'AW-OB-01', 'WVWZZZ1KZAW002001')
    events = OutboundEventRepository().list_after(TEST_COMPANY_ID, 0, 100)
    livrat = [e for e in events if e['code'] == 'Livrat dealer']
    assert len(livrat) == 1
    assert livrat[0]['payload']['vin'] == 'WVWZZZ1KZAW002001'
    assert livrat[0]['payload']['order_ref'] == 'AW-OB-01'
    assert livrat[0]['payload']['has_damage'] is False


# ── dispo_status comes from the livrat_dealer setting (Task 5c, D1) ─────────

def test_reception_confirm_dispo_status_from_setting(require_real_db, bay, outbound_cleanup, logistics_cleanup):
    """The outbound payload's `dispo_status` is the status an admin mapped to
    role `livrat_dealer` — jarvis-alpha writes THAT back, not a hardcoded
    string."""
    DispoStatusRepository().set_role_statuses(TEST_COMPANY_ID, 'livrat_dealer', ['Livrat la dealer ✓'])
    _confirm_clean_reception(bay, 'AW-OB-02', 'WVWZZZ1KZAW002002')
    events = OutboundEventRepository().list_after(TEST_COMPANY_ID, 0, 100)
    livrat = [e for e in events if e['code'] == 'Livrat dealer']
    assert len(livrat) == 1
    assert livrat[0]['payload']['dispo_status'] == 'Livrat la dealer ✓'


def test_reception_confirm_dispo_status_null_when_unmapped(require_real_db, bay, outbound_cleanup, logistics_cleanup):
    """With no `livrat_dealer` status configured, `dispo_status` is null (the
    event still carries the CODE 'Livrat dealer')."""
    _confirm_clean_reception(bay, 'AW-OB-03', 'WVWZZZ1KZAW002003')
    events = OutboundEventRepository().list_after(TEST_COMPANY_ID, 0, 100)
    livrat = [e for e in events if e['code'] == 'Livrat dealer']
    assert len(livrat) == 1
    assert livrat[0]['payload']['dispo_status'] is None


# ── shared-secret auth ─────────────────────────────────────────────────────

def test_outbound_get_rejects_when_unconfigured(app, monkeypatch, require_real_db):
    monkeypatch.delenv('LOGISTICS_INTAKE_SECRET', raising=False)
    monkeypatch.delenv('LOGISTICS_INTAKE_ALLOW_UNAUTH', raising=False)
    r = app.test_client().get('/api/logistics/outbound/events', query_string={'company_id': TEST_COMPANY_ID})
    assert r.status_code == 503


def test_outbound_get_rejects_wrong_secret(app, monkeypatch, require_real_db):
    monkeypatch.setenv('LOGISTICS_INTAKE_SECRET', 's3cr3t')
    r = app.test_client().get('/api/logistics/outbound/events',
                              query_string={'company_id': TEST_COMPANY_ID},
                              headers={'X-Intake-Secret': 'wrong'})
    assert r.status_code == 401


# ── list after cursor + company scope ──────────────────────────────────────

def test_outbound_get_lists_after_cursor_company_scoped(app, monkeypatch, bay, outbound_cleanup, logistics_cleanup):
    monkeypatch.setenv('LOGISTICS_INTAKE_ALLOW_UNAUTH', '1')
    monkeypatch.delenv('LOGISTICS_INTAKE_SECRET', raising=False)
    repo = OutboundEventRepository()
    repo.enqueue(TEST_COMPANY_ID, 'AW-OB-10', 'VIN10', 'Livrat dealer', {'order_ref': 'AW-OB-10'})
    e2 = repo.enqueue(TEST_COMPANY_ID, 'AW-OB-11', 'VIN11', 'Livrat dealer', {'order_ref': 'AW-OB-11'})
    repo.enqueue(OTHER_COMPANY_ID, 'AW-OB-12', 'VIN12', 'Livrat dealer', {'order_ref': 'AW-OB-12'})

    r = app.test_client().get('/api/logistics/outbound/events',
                              query_string={'company_id': TEST_COMPANY_ID, 'after': 0})
    body = r.get_json()
    assert r.status_code == 200
    vins = {e['vin'] for e in body['events']}
    assert vins == {'VIN10', 'VIN11'}  # OTHER_COMPANY's VIN12 never appears

    r2 = app.test_client().get('/api/logistics/outbound/events',
                               query_string={'company_id': TEST_COMPANY_ID, 'after': e2['id']})
    assert r2.get_json()['events'] == []


# ── ack ─────────────────────────────────────────────────────────────────────

def test_outbound_ack_marks_delivered(app, monkeypatch, outbound_cleanup, require_real_db):
    monkeypatch.setenv('LOGISTICS_INTAKE_ALLOW_UNAUTH', '1')
    monkeypatch.delenv('LOGISTICS_INTAKE_SECRET', raising=False)
    repo = OutboundEventRepository()
    e1 = repo.enqueue(TEST_COMPANY_ID, 'AW-OB-20', 'VIN20', 'Livrat dealer', {})

    r = app.test_client().post('/api/logistics/outbound/events/ack',
                               json={'company_id': TEST_COMPANY_ID, 'up_to_id': e1['id']})
    assert r.status_code == 200
    assert r.get_json()['acked'] == 1
    # Delivered events are not re-listed past the cursor, and ack is idempotent.
    again = app.test_client().post('/api/logistics/outbound/events/ack',
                                   json={'company_id': TEST_COMPANY_ID, 'up_to_id': e1['id']})
    assert again.get_json()['acked'] == 0


# ── unmatched enqueues only after association ──────────────────────────────

def test_unmatched_reception_enqueues_only_after_association(require_real_db, bay, outbound_cleanup, logistics_cleanup, monkeypatch):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_users', lambda *a, **k: None)
    vin = 'WVWZZZ1KZAW002099'

    vehicle, task, _ = reception_service.create_unmatched_reception(
        vin=vin, cmr_document='k.pdf', note='x', company_id=TEST_COMPANY_ID, actor='Yard')
    # Receive it while still 'în clarificare' — NO Livrat dealer yet.
    cmr = LogisticsDocumentRepository().create({'vehicle_id': vehicle['id'], 'company_id': TEST_COMPANY_ID,
                                               'document_type': 'cmr', 'title': 'CMR', 'file_url': 'k.pdf'})
    move_task(task['id'], 'Finalizat', {'reception': {
        'vin': vin, 'location_id': bay['location_id'], 'position_id': bay['id'],
        'keys': 1, 'condition': 'Bună', 'cmr_document_id': cmr['id'],
        'checklist': [{'item': 'ext', 'done': True}], 'has_damage': False}})

    repo = OutboundEventRepository()
    assert [e for e in repo.list_after(TEST_COMPANY_ID, 0, 100) if e['code'] == 'Livrat dealer'] == []

    # A later feed event associates the VIN — now it is enqueued.
    apply_event({'order_ref': 'AW-REAL-200', 'code': 'Transport in derulare', 'event_ts': 2000,
                 'payload': {'company_id': TEST_COMPANY_ID, 'vin': vin}})
    livrat = [e for e in repo.list_after(TEST_COMPANY_ID, 0, 100) if e['code'] == 'Livrat dealer']
    assert len(livrat) == 1
    assert livrat[0]['payload']['order_ref'] == 'AW-REAL-200'
