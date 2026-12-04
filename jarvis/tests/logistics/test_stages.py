"""Phase 2 — the derived 6-column stage board (design doc
`2026-12-04-jarvis-parc-flux01-stage-board-design.md`).

`derive_stage` is a PURE function over existing facts: every car resolves to
exactly ONE resting column, evaluated 6→1 (Predat > Pregătit > Daună(repair) >
În pregătire(request) > Recepționat > În tranzit), first match wins — so a
damaged car that already has a delivery request stays in Daună. `list_stages`
groups the company-scoped cars into the six columns with their chips, deriving
everything from EXISTING state (no new DB columns); the browser route
`GET /api/logistics/stages` exposes it, company-scoped like the register.

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import uuid  # noqa: E402

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_cursor, get_db, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
from logistics.repositories.damage_repository import DamageRepository  # noqa: E402
from logistics.repositories.delivery_request_repository import DeliveryRequestRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.services import stages  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

OTHER_COMPANY_ID = 990003  # a second tenant, used only to prove company-scoping

_vehicle_repo = LogisticsVehicleRepository()
_request_repo = DeliveryRequestRepository()
_task_repo = TaskRepository()
_damage_repo = DamageRepository()


# ── helpers (mirror test_readiness.py's fixtures) ────────────────────────────

def _vehicle(order_ref, company_id=TEST_COMPANY_ID, destinatie='Intern', **extra):
    return _vehicle_repo.create_vehicle({'order_ref': order_ref, 'company_id': company_id,
                                         'destinatie': destinatie, **extra})


def _receive(vehicle_id):
    """Move a car out of 'În tranzit' (reception confirmed → received)."""
    _vehicle_repo.update_vehicle(vehicle_id, {'etapa_parc': 'În pregătire'})


def _set_predare(vehicle_id, predare):
    """Set `predare` directly — 'Pregătit de predare' is guarded against plain
    update_vehicle writes (Task 9), so the board-setup goes through raw SQL."""
    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute('UPDATE logistics_vehicles SET predare = %s WHERE id = %s', (predare, vehicle_id))
        conn.commit()
    finally:
        release_db(conn)


def _request(vehicle_id, **extra):
    return _request_repo.create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                                 'status': 'Solicitată', **extra})


def _open_cmr_damage(vehicle_id, claim_status='De trimis'):
    return _damage_repo.create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                                'zone': 'x', 'source': 'Daună CMR', 'repair_status': 'Deschisă',
                                'claim_status': claim_status})


def _reception_task(vehicle_id, status='De făcut'):
    return _task_repo.create_task({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                                   'action': 'Confirmă recepția', 'type': 'Recepție', 'status': status})


def _prep_task(vehicle_id, flow_step, status='De făcut'):
    return _task_repo.create_task({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                                   'action': flow_step, 'type': 'Programare',
                                   'flow_step': flow_step, 'status': status})


def _col(result, key):
    """The one column dict with this key from a list_stages() result."""
    return next(c for c in result['columns'] if c['key'] == key)


def _ids_in(result, key):
    return {car['id'] for car in _col(result, key)['cars']}


# ── pure derive_stage: one resting column per car, evaluated 6→1 ─────────────

def test_derive_in_tranzit():
    assert stages.derive_stage(
        {'etapa_parc': 'În tranzit', 'predare': 'În așteptare'}) == stages.STAGE_IN_TRANZIT


def test_derive_receptionat():
    assert stages.derive_stage(
        {'etapa_parc': 'În pregătire', 'predare': 'În așteptare'}) == stages.STAGE_RECEPTIONAT


def test_derive_dauna_when_open_repair():
    assert stages.derive_stage(
        {'etapa_parc': 'În pregătire', 'predare': 'Blocat',
         'has_open_cmr_repair': True}) == stages.STAGE_DAUNA


def test_derive_in_pregatire_when_active_request():
    assert stages.derive_stage(
        {'etapa_parc': 'În pregătire', 'predare': 'În așteptare',
         'has_active_request': True}) == stages.STAGE_IN_PREGATIRE


def test_derive_pregatit():
    assert stages.derive_stage(
        {'etapa_parc': 'În pregătire', 'predare': 'Pregătit de predare'}) == stages.STAGE_PREGATIT


def test_derive_predat():
    assert stages.derive_stage(
        {'etapa_parc': 'În pregătire', 'predare': 'Predat'}) == stages.STAGE_PREDAT


def test_derive_damaged_with_request_stays_dauna():
    """Edge (design doc): a damaged car that already has a delivery request
    stays in Daună/Reparație — repair is checked before prep (6→1)."""
    assert stages.derive_stage(
        {'etapa_parc': 'În pregătire', 'predare': 'Blocat',
         'has_open_cmr_repair': True, 'has_active_request': True}) == stages.STAGE_DAUNA


def test_columns_are_the_six_in_left_to_right_order():
    keys = [c[0] for c in stages.STAGE_COLUMNS]
    assert keys == [
        stages.STAGE_IN_TRANZIT, stages.STAGE_RECEPTIONAT, stages.STAGE_DAUNA,
        stages.STAGE_IN_PREGATIRE, stages.STAGE_PREGATIT, stages.STAGE_PREDAT,
    ]


# ── list_stages: scoped grouping, one car per column ─────────────────────────

def test_list_stages_groups_one_car_per_column(require_real_db, logistics_cleanup):
    tranzit = _vehicle('AW-ST-TR')                                   # etapa default 'În tranzit'

    receptionat = _vehicle('AW-ST-RC'); _receive(receptionat['id'])  # received, nothing else

    dauna = _vehicle('AW-ST-DN'); _receive(dauna['id']); _open_cmr_damage(dauna['id'])

    pregatire = _vehicle('AW-ST-PG'); _receive(pregatire['id']); _request(pregatire['id'])

    pregatit = _vehicle('AW-ST-PR'); _receive(pregatit['id'])
    _set_predare(pregatit['id'], 'Pregătit de predare')

    predat = _vehicle('AW-ST-PD'); _receive(predat['id'])
    _set_predare(predat['id'], 'Predat')

    result = stages.list_stages(company_id=TEST_COMPANY_ID)

    assert tranzit['id'] in _ids_in(result, stages.STAGE_IN_TRANZIT)
    assert receptionat['id'] in _ids_in(result, stages.STAGE_RECEPTIONAT)
    assert dauna['id'] in _ids_in(result, stages.STAGE_DAUNA)
    assert pregatire['id'] in _ids_in(result, stages.STAGE_IN_PREGATIRE)
    assert pregatit['id'] in _ids_in(result, stages.STAGE_PREGATIT)
    assert predat['id'] in _ids_in(result, stages.STAGE_PREDAT)
    # every car lands in exactly one column
    everywhere = [car['id'] for c in result['columns'] for car in c['cars']]
    assert len(everywhere) == len(set(everywhere))


def test_list_stages_damaged_with_request_stays_in_dauna(require_real_db, logistics_cleanup):
    v = _vehicle('AW-ST-DR'); _receive(v['id'])
    _request(v['id'])              # a provisional request exists
    _open_cmr_damage(v['id'])      # but the CMR repair is still open
    result = stages.list_stages(company_id=TEST_COMPANY_ID)
    assert v['id'] in _ids_in(result, stages.STAGE_DAUNA)
    assert v['id'] not in _ids_in(result, stages.STAGE_IN_PREGATIRE)


def test_list_stages_is_company_scoped(require_real_db, logistics_cleanup):
    mine = _vehicle('AW-ST-MINE')
    other = _vehicle('AW-ST-OTHER', company_id=OTHER_COMPANY_ID)
    try:
        result = stages.list_stages(company_id=TEST_COMPANY_ID)
        everywhere = {car['id'] for c in result['columns'] for car in c['cars']}
        assert mine['id'] in everywhere
        assert other['id'] not in everywhere
    finally:
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_vehicles WHERE company_id = %s', (OTHER_COMPANY_ID,))
            conn.commit()
        finally:
            release_db(conn)


def test_receptionat_card_shows_clarificare_chip(require_real_db, logistics_cleanup):
    v = _vehicle('AW-ST-CL', association_status='În clarificare'); _receive(v['id'])
    result = stages.list_stages(company_id=TEST_COMPANY_ID)
    card = next(c for c in _col(result, stages.STAGE_RECEPTIONAT)['cars'] if c['id'] == v['id'])
    assert any('clarificare' in chip['label'].lower() for chip in card['chips'])


def test_in_pregatire_card_shows_blocker_and_short_notice_chips(require_real_db, logistics_cleanup):
    v = _vehicle('AW-ST-BL'); _receive(v['id'])
    _request(v['id'], short_notice=True)
    _prep_task(v['id'], 'tech_check', status='De făcut')   # → tehnic blocker
    result = stages.list_stages(company_id=TEST_COMPANY_ID)
    card = next(c for c in _col(result, stages.STAGE_IN_PREGATIRE)['cars'] if c['id'] == v['id'])
    labels = ' | '.join(chip['label'].lower() for chip in card['chips'])
    assert 'tehnic' in labels                       # the readiness blocker chip
    assert 'preaviz' in labels                       # short-notice chip


def test_dauna_card_shows_claim_status_chip(require_real_db, logistics_cleanup):
    v = _vehicle('AW-ST-CLM'); _receive(v['id'])
    _open_cmr_damage(v['id'], claim_status='Trimis la importator')
    result = stages.list_stages(company_id=TEST_COMPANY_ID)
    card = next(c for c in _col(result, stages.STAGE_DAUNA)['cars'] if c['id'] == v['id'])
    assert any('importator' in chip['label'].lower() for chip in card['chips'])


def test_in_tranzit_card_shows_lipsa_chip_for_blocked_reception(require_real_db, logistics_cleanup):
    v = _vehicle('AW-ST-LP')                           # stays 'În tranzit'
    _reception_task(v['id'], status='Blocat')          # missing at unload
    result = stages.list_stages(company_id=TEST_COMPANY_ID)
    card = next(c for c in _col(result, stages.STAGE_IN_TRANZIT)['cars'] if c['id'] == v['id'])
    assert any('lipsă' in chip['label'].lower() for chip in card['chips'])


# ── route: GET /api/logistics/stages ─────────────────────────────────────────

class _FakeUser:
    def __init__(self, company_id, user_id=42):
        self.id = user_id
        self.company_id = company_id
        self.name = 'Test Stages User'
        self.email = 'stages@example.com'
        self.is_authenticated = True
        self.can_access_logistics = True
        self.can_access_settings = False


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True
    return flask_app


def _client_as(app, monkeypatch, company_id):
    import logistics.routes.vehicles as vehicles_routes
    monkeypatch.setattr(vehicles_routes, 'current_user', _FakeUser(company_id))
    return app.test_client()


def test_stages_route_returns_six_columns_scoped(require_real_db, logistics_cleanup, app, monkeypatch):
    mine = _vehicle('AW-ST-RT'); _receive(mine['id'])
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    resp = client.get('/api/logistics/stages')
    assert resp.status_code == 200
    data = resp.get_json()
    assert [c['key'] for c in data['columns']] == [k for k, _ in stages.STAGE_COLUMNS]
    ids = {car['id'] for c in data['columns'] for car in c['cars']}
    assert mine['id'] in ids


def test_stages_route_requires_logistics_access(require_real_db, logistics_cleanup, app, monkeypatch):
    import logistics.routes.vehicles as vehicles_routes
    denied = _FakeUser(TEST_COMPANY_ID)
    denied.can_access_logistics = False
    monkeypatch.setattr(vehicles_routes, 'current_user', denied)
    resp = app.test_client().get('/api/logistics/stages')
    assert resp.status_code == 403
