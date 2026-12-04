"""Task 6 — readiness: the single gate deciding a car may be marked
`Pregătit de predare` (R9/R17). Table-driven blocker detection (one per kind
+ an all-green case), evaluate() is a pure read, and mark_ready/sync_predare
flip `predare` correctly.

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import uuid

import pytest

from database import get_cursor, get_db, release_db
from logistics.repositories.accessory_repository import AccessoryRepository
from logistics.repositories.damage_repository import DamageRepository
from logistics.repositories.delivery_request_repository import DeliveryRequestRepository
from logistics.repositories.history_repository import HistoryRepository
from logistics.repositories.location_repository import LocationRepository, PositionRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services import readiness
from logistics.services.moves import MoveError

from .conftest import TEST_COMPANY_ID

_vehicle_repo = LogisticsVehicleRepository()
_request_repo = DeliveryRequestRepository()
_task_repo = TaskRepository()
_damage_repo = DamageRepository()
_accessory_repo = AccessoryRepository()


def _vehicle(order_ref, destinatie='Intern'):
    return _vehicle_repo.create_vehicle({'order_ref': order_ref, 'company_id': TEST_COMPANY_ID,
                                         'destinatie': destinatie})


def _request(vehicle_id, **extra):
    return _request_repo.create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                                 'status': 'Solicitată', **extra})


def _prep_task(vehicle_id, flow_step, status='De făcut'):
    return _task_repo.create_task({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                                   'action': flow_step, 'type': 'Programare',
                                   'flow_step': flow_step, 'status': status})


def _open_cmr_damage(vehicle_id):
    return _damage_repo.create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                                'zone': 'x', 'source': 'Daună CMR', 'repair_status': 'Deschisă'})


@pytest.fixture
def bay(require_real_db):
    lr, pr = LocationRepository(), PositionRepository()
    s = uuid.uuid4().hex[:8]
    loc = lr.create_location({'name': 'Showroom', 'code': f'TST-RD-{s}', 'company_id': TEST_COMPANY_ID})
    pos = pr.create_position({'location_id': loc['id'], 'code': f'SHOW-{s}', 'company_id': TEST_COMPANY_ID})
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


def _kinds(vehicle_id):
    return {b['kind'] for b in readiness.evaluate(vehicle_id)['blockers']}


# ── one failing scenario per blocker kind ──────────────────────────────────

def test_blocker_flux_nedefinit(require_real_db, logistics_cleanup):
    """A car whose destination has no flows.py entry can never be ready — it
    reports flux_nedefinit, not the Intern prep blockers."""
    v = _vehicle('AW-RD-FLX', destinatie='Export')  # no FLOWS entry
    result = readiness.evaluate(v['id'])
    assert result['ready'] is False
    assert 'flux_nedefinit' in {b['kind'] for b in result['blockers']}
    assert 'tehnic' not in {b['kind'] for b in result['blockers']}


def test_blocker_fara_solicitare(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-01')
    assert 'fara_solicitare' in _kinds(v['id'])
    assert readiness.evaluate(v['id'])['ready'] is False


def test_blocker_reparatie(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-02')
    _request(v['id'])
    _open_cmr_damage(v['id'])
    assert 'reparatie' in _kinds(v['id'])


def test_blocker_tehnic(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-03')
    _request(v['id'])
    _prep_task(v['id'], 'tech_check', status='De făcut')
    assert 'tehnic' in _kinds(v['id'])


def test_blocker_cosmetica(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-04')
    _request(v['id'])
    _prep_task(v['id'], 'cosmetic', status='În lucru')
    assert 'cosmetica' in _kinds(v['id'])


def test_blocker_numere(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-05')
    _request(v['id'])
    _prep_task(v['id'], 'plates', status='De făcut')
    assert 'numere' in _kinds(v['id'])


def test_blocker_accesoriu(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-06')
    req = _request(v['id'])
    _accessory_repo.create({'vehicle_id': v['id'], 'company_id': TEST_COMPANY_ID,
                            'request_id': req['id'], 'name': 'Covorașe', 'status': 'Comandat'})
    assert 'accesoriu' in _kinds(v['id'])


def test_all_green_is_ready(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-07')
    _request(v['id'])
    for step in ('tech_check', 'cosmetic', 'plates'):
        _prep_task(v['id'], step, status='Finalizat')
    result = readiness.evaluate(v['id'])
    assert result['ready'] is True
    assert result['blockers'] == []


def test_evaluate_is_pure_no_writes(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-08')
    _request(v['id'])
    _prep_task(v['id'], 'tech_check', status='De făcut')
    before_predare = _vehicle_repo.get_vehicle_by_id(v['id'])['predare']
    before_history = len(HistoryRepository().list_history_for_vehicle(v['id']))

    readiness.evaluate(v['id'])
    readiness.evaluate(v['id'])

    assert _vehicle_repo.get_vehicle_by_id(v['id'])['predare'] == before_predare
    assert len(HistoryRepository().list_history_for_vehicle(v['id'])) == before_history


# ── mark_ready ─────────────────────────────────────────────────────────────

def test_mark_ready_rejects_when_blocked(require_real_db, bay, logistics_cleanup):
    v = _vehicle('AW-RD-10')  # no request -> fara_solicitare
    with pytest.raises(MoveError) as excinfo:
        readiness.mark_ready(v['id'], actor='Logistician', position_id=bay['id'])
    assert excinfo.value.code == 'not_ready'
    assert any(b['kind'] == 'fara_solicitare' for b in excinfo.value.details['blockers'])


def test_mark_ready_succeeds_when_green(require_real_db, bay, logistics_cleanup, monkeypatch):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: None)
    v = _vehicle('AW-RD-11')
    _request(v['id'])
    for step in ('tech_check', 'cosmetic', 'plates'):
        _prep_task(v['id'], step, status='Finalizat')

    updated = readiness.mark_ready(v['id'], actor='Logistician', position_id=bay['id'])
    assert updated['predare'] == 'Pregătit de predare'
    assert updated['position_id'] == bay['id']
    assert updated['location_id'] == bay['location_id']

    events = [h['event_type'] for h in HistoryRepository().list_history_for_vehicle(v['id'])]
    assert 'ready_for_handover' in events


def test_mark_ready_rejects_foreign_position(require_real_db, logistics_cleanup):
    other = 990003
    lr, pr = LocationRepository(), PositionRepository()
    s = uuid.uuid4().hex[:8]
    loc = lr.create_location({'name': 'X', 'code': f'TST-FP-{s}', 'company_id': other})
    pos = pr.create_position({'location_id': loc['id'], 'code': f'FP-{s}', 'company_id': other})
    try:
        v = _vehicle('AW-RD-12')
        _request(v['id'])
        for step in ('tech_check', 'cosmetic', 'plates'):
            _prep_task(v['id'], step, status='Finalizat')
        with pytest.raises(MoveError) as excinfo:
            readiness.mark_ready(v['id'], actor='L', position_id=pos['id'])
        assert excinfo.value.code == 'ready_invalid_position'
    finally:
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_positions WHERE id = %s', (pos['id'],))
            cur.execute('DELETE FROM logistics_locations WHERE id = %s', (loc['id'],))
            conn.commit()
        finally:
            release_db(conn)


# ── sync_predare ───────────────────────────────────────────────────────────

def test_sync_predare_blocat_when_request_and_blockers(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-20')
    _request(v['id'])
    _prep_task(v['id'], 'tech_check', status='De făcut')
    readiness.sync_predare(v['id'])
    assert _vehicle_repo.get_vehicle_by_id(v['id'])['predare'] == 'Blocat'


def test_sync_predare_asteptare_when_no_request(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-21')
    _open_cmr_damage(v['id'])  # a blocker, but no request -> not Blocat
    readiness.sync_predare(v['id'])
    assert _vehicle_repo.get_vehicle_by_id(v['id'])['predare'] == 'În așteptare'


def test_sync_predare_leaves_ready_when_clean(require_real_db, logistics_cleanup):
    v = _vehicle('AW-RD-22')
    _request(v['id'])
    for step in ('tech_check', 'cosmetic', 'plates'):
        _prep_task(v['id'], step, status='Finalizat')
    # 'Pregătit de predare' is guarded against plain writes (Task 9) — set it
    # directly in the DB for this sync_predare setup.
    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute("UPDATE logistics_vehicles SET predare = 'Pregătit de predare' WHERE id = %s", (v['id'],))
        conn.commit()
    finally:
        release_db(conn)
    readiness.sync_predare(v['id'])
    assert _vehicle_repo.get_vehicle_by_id(v['id'])['predare'] == 'Pregătit de predare'
