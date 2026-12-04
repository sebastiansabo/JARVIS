"""Task 3 — yard VIN lookup, the Stoc Curtici mirror rule, sales-field
storage on intake, and unmatched ("în clarificare") reception + its merge
with a later feed event (R1, R2).

DB-backed via the shared logistics conftest; seeds under company_id=990002.
logistics_dispo_stock has no FK to logistics_vehicles, so it needs its own
cleanup (the shared logistics_cleanup only cascades from vehicles).
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_cursor, get_db, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.group_repository import GroupRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.services.intake import apply_event  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

OTHER_COMPANY_ID = 990003
VIN_A = 'WAUZZZF27RN012345'


class _FakeUser:
    def __init__(self, company_id, can_access_logistics=True):
        self.company_id = company_id
        self.can_access_logistics = can_access_logistics
        self.id = 7
        self.name = 'Yard User'
        self.email = 'yard@example.com'
        self.is_authenticated = True


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True
    return flask_app


def _client(app, monkeypatch, company_id=TEST_COMPANY_ID, can_access_logistics=True):
    import logistics.routes.reception as reception_routes
    user = _FakeUser(company_id, can_access_logistics)
    monkeypatch.setattr(vehicles_routes, 'current_user', user)
    monkeypatch.setattr(reception_routes, 'current_user', user)
    return app.test_client()


@pytest.fixture
def stock_cleanup(require_real_db):
    def _wipe():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_dispo_stock WHERE company_id IN (%s, %s)',
                        (TEST_COMPANY_ID, OTHER_COMPANY_ID))
            cur.execute('DELETE FROM logistics_group_members WHERE company_id = %s', (TEST_COMPANY_ID,))
            conn.commit()
        finally:
            release_db(conn)
    _wipe()
    yield
    _wipe()


def _transport(order_ref, vin, company_id=TEST_COMPANY_ID, **payload):
    return apply_event({
        'order_ref': order_ref, 'code': 'Transport in derulare', 'event_ts': 1000,
        'payload': {'company_id': company_id, 'vin': vin, 'destinatie': 'Intern', **payload},
    })


# ── VIN lookup ───────────────────────────────────────────────────────────

def test_lookup_in_transit_car(app, monkeypatch, require_real_db, logistics_cleanup):
    created = _transport('AW-LK-01', VIN_A)
    client = _client(app, monkeypatch)
    r = client.get('/api/logistics/reception/lookup', query_string={'vin': VIN_A})
    assert r.status_code == 200
    body = r.get_json()
    assert body['match'] == 'tranzit'
    assert body['vehicle']['id'] == created['vehicle_id']
    assert body['task']['id'] is not None


def test_lookup_already_received_car(app, monkeypatch, require_real_db, logistics_cleanup):
    created = _transport('AW-LK-02', VIN_A)
    LogisticsVehicleRepository().update_vehicle(created['vehicle_id'], {'etapa_parc': 'În pregătire'})
    client = _client(app, monkeypatch)
    body = client.get('/api/logistics/reception/lookup', query_string={'vin': VIN_A}).get_json()
    assert body['match'] == 'parc'


def test_lookup_curtici_stock(app, monkeypatch, stock_cleanup, logistics_cleanup):
    apply_event({
        'order_ref': 'AW-LK-03', 'code': 'Stoc Curtici', 'event_ts': 1000,
        'payload': {'company_id': TEST_COMPANY_ID, 'vin': VIN_A, 'model': 'Audi Q5',
                    'status': 'Intrare Curtici'},
    })
    client = _client(app, monkeypatch)
    body = client.get('/api/logistics/reception/lookup', query_string={'vin': VIN_A}).get_json()
    assert body['match'] == 'curtici'
    assert body['dispo']['vin'] == VIN_A
    assert body['dispo']['model'] == 'Audi Q5'


def test_lookup_none(app, monkeypatch, require_real_db, stock_cleanup, logistics_cleanup):
    client = _client(app, monkeypatch)
    body = client.get('/api/logistics/reception/lookup', query_string={'vin': 'ZZZNOTHERE0000001'}).get_json()
    assert body['match'] == 'none'


def test_lookup_other_company_vin_not_returned(app, monkeypatch, require_real_db, logistics_cleanup):
    _transport('AW-LK-04', VIN_A, company_id=OTHER_COMPANY_ID)
    try:
        client = _client(app, monkeypatch, company_id=TEST_COMPANY_ID)
        body = client.get('/api/logistics/reception/lookup', query_string={'vin': VIN_A}).get_json()
        assert body['match'] == 'none'
    finally:
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_vehicles WHERE company_id = %s', (OTHER_COMPANY_ID,))
            conn.commit()
        finally:
            release_db(conn)


# ── Stoc Curtici rule + Transport mirror removal ───────────────────────────

def test_stoc_curtici_rule_mirrors_without_vehicle(app, monkeypatch, stock_cleanup, logistics_cleanup):
    result = apply_event({
        'order_ref': 'AW-SC-01', 'code': 'Stoc Curtici', 'event_ts': 1000,
        'payload': {'company_id': TEST_COMPANY_ID, 'vin': VIN_A, 'model': 'Audi A6'},
    })
    assert result['result'] != 'ignored'
    # No vehicle, no task created — just the mirror row.
    assert LogisticsVehicleRepository().get_vehicle_by_order_ref_or_vin('AW-SC-01', VIN_A, TEST_COMPANY_ID) is None
    from logistics.repositories.dispo_stock_repository import DispoStockRepository
    assert DispoStockRepository().get_by_vin(TEST_COMPANY_ID, VIN_A) is not None


def test_transport_removes_curtici_mirror(app, monkeypatch, stock_cleanup, logistics_cleanup):
    apply_event({
        'order_ref': 'AW-SC-02', 'code': 'Stoc Curtici', 'event_ts': 1000,
        'payload': {'company_id': TEST_COMPANY_ID, 'vin': VIN_A},
    })
    from logistics.repositories.dispo_stock_repository import DispoStockRepository
    assert DispoStockRepository().get_by_vin(TEST_COMPANY_ID, VIN_A) is not None

    _transport('AW-SC-02', VIN_A)
    assert DispoStockRepository().get_by_vin(TEST_COMPANY_ID, VIN_A) is None


# ── Sales/stock fields carried from the feed ───────────────────────────────

def test_transport_stores_sales_fields(app, monkeypatch, require_real_db, logistics_cleanup):
    created = _transport('AW-SF-01', VIN_A, tip_stoc='Comandă', sales_user_id=42,
                         sales_advisor_name='Popescu Andrei', client_name='SC Exemplu SRL')
    v = LogisticsVehicleRepository().get_vehicle_by_id(created['vehicle_id'])
    assert v['tip_stoc'] == 'Comandă'
    assert v['sales_user_id'] == 42
    assert v['sales_advisor_name'] == 'Popescu Andrei'
    assert v['client_name'] == 'SC Exemplu SRL'


# ── Unmatched reception + Dispo notification + merge ───────────────────────

def test_unmatched_reception_creates_clarificare_and_notifies_dispo(app, monkeypatch, stock_cleanup, logistics_cleanup):
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Dispo', [555])
    calls = []
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_users',
                        lambda user_ids, title, message=None, **kw: calls.append((list(user_ids), title)))

    client = _client(app, monkeypatch)
    r = client.post('/api/logistics/reception/unmatched',
                    json={'vin': VIN_A, 'cmr_document': 'cmr-key.pdf', 'note': 'Sosit fără comandă'})
    assert r.status_code == 201
    body = r.get_json()
    assert body['vehicle']['order_ref'] == f'VIN:{VIN_A}'
    assert body['vehicle']['association_status'] == 'În clarificare'
    assert body['task']['type'] == 'Recepție'
    assert body['task']['status'] != 'Finalizat'

    history = [h['event_type'] for h in
               __import__('logistics.repositories.history_repository', fromlist=['HistoryRepository'])
               .HistoryRepository().list_history_for_vehicle(body['vehicle']['id'])]
    assert 'reception_unmatched' in history
    assert calls and 555 in calls[0][0]


def test_unmatched_then_transport_merges_no_duplicate(app, monkeypatch, stock_cleanup, logistics_cleanup):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_users', lambda *a, **k: None)

    client = _client(app, monkeypatch)
    created = client.post('/api/logistics/reception/unmatched',
                          json={'vin': VIN_A, 'cmr_document': 'k.pdf', 'note': 'x'}).get_json()
    vehicle_id = created['vehicle']['id']

    # A later feed event for the same VIN brings the real order number.
    result = _transport('AW-REAL-99', VIN_A)
    assert result['result'] == 'updated'
    assert result['vehicle_id'] == vehicle_id  # same row, not a second vehicle

    v = LogisticsVehicleRepository().get_vehicle_by_id(vehicle_id)
    assert v['order_ref'] == 'AW-REAL-99'
    assert v['association_status'] == 'Asociat'

    reception_tasks = TaskRepository().list_tasks({'vehicle_id': vehicle_id, 'type': 'Recepție'})
    assert len(reception_tasks) == 1  # no second Recepție task
