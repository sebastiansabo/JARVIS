"""Tests for the Fișa mașinii aggregate (vehicle detail).

Layers:
  1. `build_core_detail` — logistics sections (identity + location/bay, history,
     tasks, checklist, îngrijire). Real DB.
  2. `build_vehicle_detail` — adds the CarPark `carpark` section matched by VIN
     (Task 2). Real DB.
  3. Route `GET /api/logistics/vehicles/<id>` — company-scoped 403/404 (Task 3).

Runs against localhost/defaultdb (conftest probe). Seeds under TEST_COMPANY_ID
(990002, cleaned by `logistics_cleanup`).

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb \
        venv/bin/python -m pytest tests/logistics/test_vehicle_detail.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.history_repository import HistoryRepository  # noqa: E402
from logistics.repositories.checklist_repository import ChecklistRepository  # noqa: E402
from logistics.repositories.location_repository import (  # noqa: E402
    LocationRepository,
    PositionRepository,
)
from logistics.services import vehicle_detail as vd_module  # noqa: E402
from logistics.services.vehicle_detail import (  # noqa: E402
    build_core_detail,
    build_vehicle_detail,
)

from database import get_db, get_cursor, release_db  # noqa: E402
import pytest  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_FISA_VIN = 'FISATESTVIN000001'  # 17 chars, sentinel — never a real car


@pytest.fixture
def logistics_loc_cleanup(require_real_db):
    """Clear this sentinel company's locations before AND after — logistics
    locations have a globally-unique `code`, and `logistics_cleanup` only clears
    vehicles, so a seeded location would otherwise collide across runs.
    Positions cascade via logistics_positions.location_id ON DELETE CASCADE.
    Deletes vehicles first (vehicles.location_id has no ON DELETE CASCADE), so
    the order relative to `logistics_cleanup` doesn't matter."""
    def _wipe():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_vehicles WHERE company_id = %s', (TEST_COMPANY_ID,))
            cur.execute('DELETE FROM logistics_locations WHERE company_id = %s', (TEST_COMPANY_ID,))
            conn.commit()
        finally:
            release_db(conn)
    _wipe()
    yield
    _wipe()


def _seed_full_vehicle():
    """Seed a vehicle at a location/position with history, two tasks (one
    Îngrijire), and a checklist for its destination. Returns the vehicle id."""
    loc = LocationRepository().create_location(
        {'company_id': TEST_COMPANY_ID, 'name': 'Calea Turzii', 'code': 'CT'})
    pos = PositionRepository().create_position(
        {'company_id': TEST_COMPANY_ID, 'location_id': loc['id'], 'code': 'A-02'})
    veh = LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-FISA-1', 'model': 'Audi A4', 'vin': 'WAUZZZ8V1FA000001',
        'plate': 'B-123-ABC', 'destinatie': 'AAP',
        'location_id': loc['id'], 'position_id': pos['id'],
        'company_id': TEST_COMPANY_ID,
    })
    HistoryRepository().record_history(
        veh['id'], 'reception_confirmed', None, {'bay': 'A-02'},
        'intake:jarvis-alpha', company_id=TEST_COMPANY_ID)
    trepo = TaskRepository()
    trepo.create_task({
        'vehicle_id': veh['id'], 'action': 'Recepție programată', 'type': 'Recepție',
        'status': 'De făcut', 'assignee': 'Logistică', 'company_id': TEST_COMPANY_ID})
    trepo.create_task({
        'vehicle_id': veh['id'], 'action': 'Verificare baterie 12V', 'type': 'Îngrijire',
        'status': 'În lucru', 'assignee': 'Service', 'company_id': TEST_COMPANY_ID})
    ChecklistRepository().upsert_for_destinatie(
        TEST_COMPANY_ID, 'AAP', ['Inspecție PDI', 'Documente de livrare'])
    return veh['id']


def test_build_core_detail_assembles_all_logistics_sections(require_real_db, logistics_cleanup, logistics_loc_cleanup):
    vid = _seed_full_vehicle()
    detail = build_core_detail(vid)

    assert detail['vehicle']['order_ref'] == 'AW-FISA-1'
    assert detail['vehicle']['location_name'] == 'Calea Turzii'
    assert detail['vehicle']['position_code'] == 'A-02'
    assert len(detail['history']) >= 1
    assert len(detail['tasks']) == 2
    # care = only the Îngrijire task, not every task
    assert len(detail['care']) == 1
    assert detail['care'][0]['type'] == 'Îngrijire'
    assert detail['checklist']['destinatie'] == 'AAP'
    assert detail['checklist']['items'] == ['Inspecție PDI', 'Documente de livrare']


def test_build_core_detail_returns_none_for_missing_vehicle(require_real_db, logistics_cleanup):
    assert build_core_detail(999_000_111) is None


# ── Layer 2: CarPark Costuri + Documente by VIN ──

@pytest.fixture
def carpark_fisa_cleanup(require_real_db):
    """Delete the sentinel CarPark vehicle after the test — its cost lines and
    documents cascade (ON DELETE CASCADE)."""
    yield
    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute('DELETE FROM carpark_vehicles WHERE vin = %s', (_FISA_VIN,))
        conn.commit()
    finally:
        release_db(conn)


def _seed_carpark_car_with_costs_and_docs(documents):
    """Seed a CarPark vehicle on the sentinel VIN + one cost line + the given
    documents (list of {document_type,title,file_url}). Returns carpark id."""
    from carpark.repositories.cost_line_repository import CostLineRepository
    from carpark.repositories.document_repository import DocumentRepository

    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute(
            'INSERT INTO carpark_vehicles (vin, brand, model) VALUES (%s, %s, %s) RETURNING id',
            (_FISA_VIN, 'Audi', 'A4'))
        cp_id = cur.fetchone()['id']
        conn.commit()
    finally:
        release_db(conn)

    CostLineRepository().create_line(cp_id, 'transport', planned_amount=1500, currency='EUR')
    for d in documents:
        DocumentRepository().create(cp_id, d)
    return cp_id


def _logistics_vehicle(vin):
    return LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-FISA-CP', 'model': 'Audi A4', 'vin': vin,
        'destinatie': 'AAP', 'company_id': TEST_COMPANY_ID})


def test_carpark_section_empty_when_vin_null(require_real_db, logistics_cleanup):
    vid = _logistics_vehicle(None)['id']
    carpark = build_vehicle_detail(vid)['carpark']
    assert carpark['matched'] is False
    assert carpark['costs'] == []
    assert carpark['documents'] == []


def test_carpark_costs_and_docs_matched_by_vin(require_real_db, logistics_cleanup, carpark_fisa_cleanup):
    _seed_carpark_car_with_costs_and_docs([
        {'document_type': 'talon', 'title': 'Talon', 'file_url': 'https://drive.example/talon'},
    ])
    vid = _logistics_vehicle(_FISA_VIN)['id']

    carpark = build_vehicle_detail(vid)['carpark']
    assert carpark['matched'] is True
    assert len(carpark['costs']) >= 1
    # an http(s) link passes through presign unchanged
    assert carpark['documents'][0]['file_url'] == 'https://drive.example/talon'


def test_carpark_documents_presigned(require_real_db, logistics_cleanup, carpark_fisa_cleanup, monkeypatch):
    monkeypatch.setattr(vd_module, '_presign', lambda ref: f'signed::{ref}')
    _seed_carpark_car_with_costs_and_docs([
        {'document_type': 'civ', 'title': 'CIV', 'file_url': 'logistics/civ.pdf'},
    ])
    vid = _logistics_vehicle(_FISA_VIN)['id']

    carpark = build_vehicle_detail(vid)['carpark']
    assert carpark['documents'][0]['file_url'] == 'signed::logistics/civ.pdf'


def test_carpark_section_degrades_on_error(require_real_db, logistics_cleanup, monkeypatch):
    from carpark.repositories.vehicle_repository import VehicleRepository

    def _boom(self, vin):
        raise RuntimeError('carpark down')

    monkeypatch.setattr(VehicleRepository, 'get_by_vin', _boom)
    vid = _logistics_vehicle(_FISA_VIN)['id']

    detail = build_vehicle_detail(vid)
    assert detail['carpark']['matched'] is False
    # the core sections still render — no exception bubbled up
    assert detail['vehicle']['order_ref'] == 'AW-FISA-CP'
    assert 'history' in detail


# ── Layer 3: route GET /api/logistics/vehicles/<id> ──

from flask import Flask  # noqa: E402
from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402


class _FakeUser:
    def __init__(self, company_id, is_admin=False, user_id=1):
        self.id = user_id
        self.company_id = company_id
        self.can_access_logistics = True
        self.can_access_settings = is_admin
        self.is_authenticated = True
        self.name = 'Fișa Tester'
        self.email = 'fisa@example.com'


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True
    return flask_app


def _client_as(app, monkeypatch, user):
    monkeypatch.setattr(vehicles_routes, 'current_user', user)
    return app.test_client()


def test_detail_route_admin_gets_payload(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _logistics_vehicle(None)['id']  # vin=None → no CarPark dependency
    client = _client_as(app, monkeypatch, _FakeUser(TEST_COMPANY_ID, is_admin=True))
    r = client.get(f'/api/logistics/vehicles/{vid}')
    assert r.status_code == 200
    body = r.get_json()
    assert body['vehicle']['order_ref'] == 'AW-FISA-CP'
    assert 'carpark' in body


def test_detail_route_403_for_unpermitted_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _logistics_vehicle(None)['id']  # car is in TEST_COMPANY_ID
    # non-admin whose actable set does NOT include TEST_COMPANY_ID
    monkeypatch.setattr(vehicles_routes, 'get_actable_company_ids', lambda _uid: {999})
    client = _client_as(app, monkeypatch, _FakeUser(999, is_admin=False))
    r = client.get(f'/api/logistics/vehicles/{vid}')
    assert r.status_code == 403


def test_detail_route_404_for_missing_vehicle(app, monkeypatch, require_real_db):
    client = _client_as(app, monkeypatch, _FakeUser(TEST_COMPANY_ID, is_admin=True))
    r = client.get('/api/logistics/vehicles/999000111')
    assert r.status_code == 404


def test_detail_can_write_true_for_own_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _logistics_vehicle(None)['id']  # car in TEST_COMPANY_ID
    monkeypatch.setattr(vehicles_routes, 'get_actable_company_ids', lambda _uid: {TEST_COMPANY_ID})
    client = _client_as(app, monkeypatch, _FakeUser(TEST_COMPANY_ID, is_admin=False))
    r = client.get(f'/api/logistics/vehicles/{vid}')
    assert r.status_code == 200
    assert r.get_json()['can_write'] is True


def test_detail_can_write_false_for_cross_company_viewer(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _logistics_vehicle(None)['id']  # car in TEST_COMPANY_ID
    # Admin in a different company may READ any car but must not get write rights.
    client = _client_as(app, monkeypatch, _FakeUser(999, is_admin=True))
    r = client.get(f'/api/logistics/vehicles/{vid}')
    assert r.status_code == 200
    assert r.get_json()['can_write'] is False
