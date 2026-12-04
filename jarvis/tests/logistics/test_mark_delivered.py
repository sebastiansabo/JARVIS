"""Phase 2 — the Predat terminus (stage-board design doc). `mark_delivered`
flips a `Pregătit de predare` car to `Predat` and enqueues a `Livrat client`
outbound event, mirroring reception's `Livrat dealer`: the event CODE is a
literal, but `payload.dispo_status` is RESOLVED from the configurable
`livrat_client` role (null when unmapped) — Phase-1's "no Dispo status string
decides behaviour in code" invariant. Logistică group only (route gate).

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_cursor, get_db, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.dispo_status_repository import DispoStatusRepository  # noqa: E402
from logistics.repositories.group_repository import GroupRepository  # noqa: E402
from logistics.repositories.history_repository import HistoryRepository  # noqa: E402
from logistics.repositories.outbound_event_repository import OutboundEventRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.services import readiness  # noqa: E402
from logistics.services.moves import MoveError  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

OTHER_COMPANY_ID = 990003

_vehicle_repo = LogisticsVehicleRepository()
_outbound_repo = OutboundEventRepository()
_dispo_repo = DispoStatusRepository()

_LIVRAT_CLIENT_CODE = 'Livrat client'


@pytest.fixture(autouse=True)
def _silence(monkeypatch, require_real_db):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_users', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_group', lambda *a, **k: [])


@pytest.fixture
def app():
    a = Flask(__name__)
    a.register_blueprint(logistics_bp)
    a.config['LOGIN_DISABLED'] = True
    return a


def _set_predare(vehicle_id, predare):
    """'Pregătit de predare' is guarded against plain update_vehicle writes
    (Task 9) — set the board-setup state through raw SQL."""
    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute('UPDATE logistics_vehicles SET predare = %s WHERE id = %s', (predare, vehicle_id))
        conn.commit()
    finally:
        release_db(conn)


def _pregatit_vehicle(order_ref, vin='VIN-DLV-0001', company_id=TEST_COMPANY_ID):
    v = _vehicle_repo.create_vehicle({'order_ref': order_ref, 'company_id': company_id,
                                      'etapa_parc': 'În pregătire', 'vin': vin, 'destinatie': 'Intern'})
    _set_predare(v['id'], 'Pregătit de predare')
    return v


def _livrat_client_events(company_id=TEST_COMPANY_ID):
    return [e for e in _outbound_repo.list_after(company_id, 0, 100) if e['code'] == _LIVRAT_CLIENT_CODE]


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


# ── service: mark_delivered ──────────────────────────────────────────────────

def test_mark_delivered_requires_pregatit(require_real_db, logistics_cleanup):
    v = _vehicle_repo.create_vehicle({'order_ref': 'AW-DLV-01', 'company_id': TEST_COMPANY_ID,
                                      'etapa_parc': 'În pregătire', 'destinatie': 'Intern'})
    with pytest.raises(MoveError) as excinfo:
        readiness.mark_delivered(v['id'], actor='Logistician')
    assert excinfo.value.code == 'not_ready_for_delivery'
    assert _vehicle_repo.get_vehicle_by_id(v['id'])['predare'] == 'În așteptare'
    assert _livrat_client_events() == []


def test_mark_delivered_sets_predat_and_history(require_real_db, logistics_cleanup):
    v = _pregatit_vehicle('AW-DLV-02')
    readiness.mark_delivered(v['id'], actor='Logistician')
    assert _vehicle_repo.get_vehicle_by_id(v['id'])['predare'] == 'Predat'
    events = [h['event_type'] for h in HistoryRepository().list_history_for_vehicle(v['id'])]
    assert 'delivered_to_client' in events


def test_mark_delivered_enqueues_livrat_client_with_mapped_dispo_status(require_real_db, logistics_cleanup):
    _dispo_repo.set_role_statuses(TEST_COMPANY_ID, 'livrat_client', ['Livrare Client'])
    v = _pregatit_vehicle('AW-DLV-03', vin='VIN-DLV-0003')
    readiness.mark_delivered(v['id'], actor='Logistician')
    events = _livrat_client_events()
    assert len(events) == 1
    payload = events[0]['payload']
    assert payload['dispo_status'] == 'Livrare Client'
    assert payload['vin'] == 'VIN-DLV-0003'
    assert payload['order_ref'] == 'AW-DLV-03'


def test_mark_delivered_dispo_status_null_when_unmapped(require_real_db, logistics_cleanup):
    v = _pregatit_vehicle('AW-DLV-04')
    readiness.mark_delivered(v['id'], actor='Logistician')
    events = _livrat_client_events()
    assert len(events) == 1
    assert events[0]['payload']['dispo_status'] is None


# ── route: POST /api/logistics/vehicles/<id>/delivered ───────────────────────

def test_delivered_route_requires_logistica_group(app, monkeypatch, logistics_cleanup):
    v = _pregatit_vehicle('AW-DLV-10')
    client = _client(app, monkeypatch, user_id=71)  # NOT in Logistică group
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/delivered')
    assert r.status_code == 403
    assert _vehicle_repo.get_vehicle_by_id(v['id'])['predare'] == 'Pregătit de predare'


def test_delivered_route_succeeds_for_logistica(app, monkeypatch, logistics_cleanup):
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Logistică', [70])
    v = _pregatit_vehicle('AW-DLV-11')
    client = _client(app, monkeypatch)
    r = client.post(f'/api/logistics/vehicles/{v["id"]}/delivered')
    assert r.status_code == 200
    assert _vehicle_repo.get_vehicle_by_id(v['id'])['predare'] == 'Predat'
    assert len(_livrat_client_events()) == 1


def test_delivered_route_rejects_foreign_company(app, monkeypatch, logistics_cleanup):
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Logistică', [70])
    other = _pregatit_vehicle('AW-DLV-12', vin='VIN-DLV-0012', company_id=OTHER_COMPANY_ID)
    try:
        client = _client(app, monkeypatch)
        r = client.post(f'/api/logistics/vehicles/{other["id"]}/delivered')
        assert r.status_code == 403
        assert _vehicle_repo.get_vehicle_by_id(other['id'])['predare'] == 'Pregătit de predare'
    finally:
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_vehicles WHERE company_id = %s', (OTHER_COMPANY_ID,))
            conn.commit()
        finally:
            release_db(conn)
