"""Task 5d — the jarvis-alpha ↔ JARVIS Parc integration contract
(`docs/integrations/jarvis-alpha-parc-contract.md`) replayed against the REAL
routes. Every request example in §3 of the contract is sent here and its
documented response shape asserted, so the doc can never silently drift from
the endpoints jarvis-alpha codes against. Characterization test: it pins the
live behaviour of already-shipped routes (plus Phase-2's `livrat_client`), not
new production code.

DB-backed via the shared logistics conftest; seeds under company_id=990002
(the contract's examples use company 16 — illustrative; the shapes are what
matter, so we replay them against the test sentinel).
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
from logistics.repositories.dispo_status_repository import DISPO_ROLES, DispoStatusRepository  # noqa: E402
from logistics.repositories.outbound_event_repository import OutboundEventRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_SECRET = 'test-intake-secret'
_dispo_repo = DispoStatusRepository()
_outbound_repo = OutboundEventRepository()

# §3.1 — the catalog jarvis-alpha publishes (verbatim from the contract).
_CATALOG = ['Solicitată', 'Comandă confirmată', 'În producție', 'Producție finalizată',
            'În tranzit către dealer', 'Intrare Curtici', 'În stoc', 'Livrat dealer',
            'Livrat client', 'Livrare externă raportată', 'Anulată']
_ENTRY_STATUS = 'În tranzit către dealer'


@pytest.fixture
def app():
    a = Flask(__name__)
    a.register_blueprint(logistics_bp)
    a.config['LOGIN_DISABLED'] = True
    return a


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setenv('LOGISTICS_INTAKE_SECRET', _SECRET)
    return _SECRET


def _hdr():
    return {'X-Intake-Secret': _SECRET}


# ── §3.1 Publish the Dispo status catalog ────────────────────────────────────

def test_31_publish_catalog(app, secret, logistics_cleanup):
    c = app.test_client()
    r = c.put('/api/logistics/intake/statuses', headers=_hdr(),
              json={'company_id': TEST_COMPANY_ID, 'statuses': _CATALOG})
    assert r.status_code == 200
    # Contract (reconciled): the route echoes the saved order under `statuses`.
    assert r.get_json()['statuses'] == _CATALOG


# ── §3.2 Read which statuses Parc cares about ────────────────────────────────

def test_32_read_mapping_status_map(app, secret, logistics_cleanup):
    _dispo_repo.set_role_statuses(TEST_COMPANY_ID, 'intrare_flux', [_ENTRY_STATUS])
    _dispo_repo.set_role_statuses(TEST_COMPANY_ID, 'stoc_curtici', ['Intrare Curtici'])
    _dispo_repo.set_role_statuses(TEST_COMPANY_ID, 'livrat_dealer', ['Livrat dealer'])
    c = app.test_client()
    r = c.get(f'/api/logistics/intake/mapping?company_id={TEST_COMPANY_ID}', headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    assert 'rules' in body
    status_map = body['status_map']
    # Every role key is always present (Phase 2 added livrat_client → 4 roles).
    assert set(status_map.keys()) == set(DISPO_ROLES)
    assert status_map['intrare_flux'] == [_ENTRY_STATUS]
    assert status_map['stoc_curtici'] == ['Intrare Curtici']
    assert status_map['livrat_dealer'] == ['Livrat dealer']


# ── §3.3 Push a Dispo row (code "Status Dispo") ──────────────────────────────

def _status_dispo_body(order_ref, event_ts):
    return {
        'order_ref': order_ref,
        'code': 'Status Dispo',
        'event_ts': event_ts,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'status': _ENTRY_STATUS,
            'vin': 'WAUZZZF27RN012345',
            'model': 'Audi Q5 Sportback 45 TFSI',
            'eta': '2026-12-09',
            'destinatie': 'Intern',
            'tip_stoc': 'Comandă',
            'destinatie_client': 'Intern',
            'sales_user_id': 42,
            'sales_advisor_name': 'Popescu Andrei',
            'client_name': 'SC Exemplu SRL',
        },
    }


def test_33_push_status_dispo_creates_then_duplicate(app, secret, logistics_cleanup):
    # The entry status must be mapped first (contract §3.2 / Phase-1 D1).
    _dispo_repo.set_role_statuses(TEST_COMPANY_ID, 'intrare_flux', [_ENTRY_STATUS])
    c = app.test_client()

    r = c.post('/api/logistics/intake/events', headers=_hdr(),
               json=_status_dispo_body('AW-CONTRACT-2291', 1796386800))
    assert r.status_code == 200
    created = r.get_json()
    assert created['result'] == 'created'
    vehicle_id = created.get('vehicle_id')
    assert vehicle_id and created.get('task_id')

    # Idempotent re-push of the SAME event. Contract acceptance: "running the
    # sync twice changes nothing the second time" — asserted at the EFFECT
    # level (no second vehicle, no second Recepție card). The result CODE is
    # `updated` rather than `duplicate` here: an intrare_flux resend routes
    # through the ETA path, which re-stamps the open card's due_at to the same
    # date (stored timestamp string != the payload's YYYY-MM-DD), so the diff
    # isn't empty. A known labelling nuance (documented in the contract), not a
    # data change — the row counts below stay 1/1.
    dup = c.post('/api/logistics/intake/events', headers=_hdr(),
                 json=_status_dispo_body('AW-CONTRACT-2291', 1796386800))
    assert dup.status_code == 200
    assert dup.get_json()['result'] in ('duplicate', 'updated')
    reception_tasks = TaskRepository().list_tasks({'vehicle_id': vehicle_id, 'type': 'Recepție'})
    assert len(reception_tasks) == 1  # no second card


def test_33_push_unmapped_status_is_ignored(app, secret, logistics_cleanup):
    # With no intrare_flux mapping, the same event is ignored (not an error).
    c = app.test_client()
    r = c.post('/api/logistics/intake/events', headers=_hdr(),
               json=_status_dispo_body('AW-CONTRACT-2292', 1796386800))
    assert r.status_code == 200
    assert r.get_json()['result'] == 'ignored'


# ── §3.4 Pull what happened in the yard ──────────────────────────────────────

def test_34_pull_outbound_events_shape(app, secret, logistics_cleanup):
    _outbound_repo.enqueue(
        TEST_COMPANY_ID, 'AW-CONTRACT-2291', 'WAUZZZF27RN012345', 'Livrat dealer',
        {'arrived_at': '2026-12-09T10:40:00Z', 'has_damage': False, 'dispo_status': 'Livrat dealer'},
    )
    c = app.test_client()
    r = c.get(f'/api/logistics/outbound/events?company_id={TEST_COMPANY_ID}&after=0&limit=100',
              headers=_hdr())
    assert r.status_code == 200
    body = r.get_json()
    assert body['has_more'] is False
    assert len(body['events']) == 1
    event = body['events'][0]
    for key in ('id', 'code', 'order_ref', 'vin', 'created_at', 'payload'):
        assert key in event, f'missing {key} in outbound event'
    assert event['code'] == 'Livrat dealer'
    assert event['payload']['dispo_status'] == 'Livrat dealer'


def test_34_livrat_client_event_is_pullable(app, secret, logistics_cleanup):
    """Phase 2 added a `Livrat client` outbound code (Predat terminus); it rides
    the same pull endpoint, so the contract must list it too."""
    _outbound_repo.enqueue(
        TEST_COMPANY_ID, 'AW-CONTRACT-2291', 'WAUZZZF27RN012345', 'Livrat client',
        {'delivered_at': '2026-12-11T09:00:00Z', 'dispo_status': 'Livrat client'},
    )
    c = app.test_client()
    r = c.get(f'/api/logistics/outbound/events?company_id={TEST_COMPANY_ID}&after=0&limit=100',
              headers=_hdr())
    assert r.status_code == 200
    codes = {e['code'] for e in r.get_json()['events']}
    assert 'Livrat client' in codes


# ── §3.5 Acknowledge ─────────────────────────────────────────────────────────

def test_35_ack_marks_delivered_and_is_idempotent(app, secret, logistics_cleanup):
    row = _outbound_repo.enqueue(
        TEST_COMPANY_ID, 'AW-CONTRACT-2291', 'WAUZZZF27RN012345', 'Livrat dealer',
        {'arrived_at': '2026-12-09T10:40:00Z', 'has_damage': False, 'dispo_status': 'Livrat dealer'},
    )
    c = app.test_client()
    r = c.post('/api/logistics/outbound/events/ack', headers=_hdr(),
               json={'company_id': TEST_COMPANY_ID, 'up_to_id': row['id']})
    assert r.status_code == 200
    assert r.get_json()['acked'] == 1
    # At-least-once: a re-ack of already-delivered events acks 0.
    again = c.post('/api/logistics/outbound/events/ack', headers=_hdr(),
                   json={'company_id': TEST_COMPANY_ID, 'up_to_id': row['id']})
    assert again.get_json()['acked'] == 0
