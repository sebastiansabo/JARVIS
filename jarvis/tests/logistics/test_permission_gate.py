"""Route-level auth gate for the Parc module — `can_access_logistics` must
be required on every browser-facing logistics route (vehicles / board /
today / calendar / rules / locations / checklists / care-programs / users /
tasks), mirroring `carpark_required` (`carpark/routes/vehicles.py`) EXACTLY.
The jarvis-alpha intake feed (`/api/logistics/intake/*`) stays
shared-secret / untouched — see routes/intake.py's own docstring — and this
file locks that in too (a regression there would silently reopen the
server-to-server feed behind a browser permission it was never meant to
need, or — worse — behind a flag an ops integration has no way to set).

Auth setup mirrors jarvis/tests/logistics/test_move_route.py: a minimal
Flask app with the real `logistics_bp` registered, `LOGIN_DISABLED` so
`@login_required` is a no-op, and `current_user` monkeypatched in
`logistics.routes.vehicles` — where `logistics_required` (the new
decorator) AND `_user_company_id` both live, so patching that one module
covers every route that imports either of them.

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb \
        venv/bin/python -m pytest jarvis/tests/logistics/test_permission_gate.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_db, get_cursor, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402


class _FakeUser:
    """Minimal current_user stand-in: just the attributes the gate + the
    company-scope helper read."""

    def __init__(self, company_id, can_access_logistics):
        self.company_id = company_id
        self.can_access_logistics = can_access_logistics
        self.name = 'Test User'
        self.email = 'user@example.com'
        self.is_authenticated = True


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True  # @login_required -> no-op
    return flask_app


def _client_as(app, monkeypatch, company_id, can_access_logistics):
    """A test client whose current_user (in logistics.routes.vehicles) is a
    _FakeUser with the given can_access_logistics flag."""
    user = _FakeUser(company_id, can_access_logistics)
    monkeypatch.setattr(vehicles_routes, 'current_user', user)
    return app.test_client()


# ── vehicles.py: GET /api/logistics/vehicles ────────────────────────────

def test_vehicles_denied_without_logistics_flag(app, monkeypatch):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID, can_access_logistics=False)
    r = client.get('/api/logistics/vehicles')
    assert r.status_code == 403


def test_vehicles_allowed_with_logistics_flag(app, monkeypatch, require_real_db):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID, can_access_logistics=True)
    r = client.get('/api/logistics/vehicles')
    assert r.status_code == 200


# ── tasks.py: GET /api/logistics/board (logistics_required imported from
# vehicles.py — proves the cross-module import wiring, not just the
# decorator's own module) ─────────────────────────────────────────────────

def test_board_denied_without_logistics_flag(app, monkeypatch):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID, can_access_logistics=False)
    r = client.get('/api/logistics/board')
    assert r.status_code == 403


def test_board_allowed_with_logistics_flag(app, monkeypatch, require_real_db):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID, can_access_logistics=True)
    r = client.get('/api/logistics/board')
    assert r.status_code == 200


# ── dashboard.py: GET /api/logistics/today ──────────────────────────────

def test_today_denied_without_logistics_flag(app, monkeypatch):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID, can_access_logistics=False)
    r = client.get('/api/logistics/today')
    assert r.status_code == 403


def test_today_allowed_with_logistics_flag(app, monkeypatch, require_real_db):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID, can_access_logistics=True)
    r = client.get('/api/logistics/today')
    assert r.status_code == 200


# ── intake.py: the two BROWSER-facing routes are gated; the two
# shared-secret jarvis-alpha routes are NOT ───────────────────────────────
#
# `/api/logistics/intake/events` carries BOTH a gated browser GET (the
# Sincronizare event-log panel) and an UNGATED shared-secret POST (the
# jarvis-alpha feed ingest) on the same path -- these tests pin that split
# so a future refactor can't accidentally gate the feed (locking out
# jarvis-alpha) or ungate the browser log.

def test_intake_events_list_denied_without_logistics_flag(app, monkeypatch, require_real_db):
    """GET /api/logistics/intake/events (Sincronizare event-log panel) is
    browser-facing -> now gated. A caller lacking can_access_logistics must
    get 403."""
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID, can_access_logistics=False)
    r = client.get('/api/logistics/intake/events')
    assert r.status_code == 403


def test_intake_events_list_allowed_with_logistics_flag(app, monkeypatch, require_real_db):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID, can_access_logistics=True)
    r = client.get('/api/logistics/intake/events')
    assert r.status_code == 200


def test_intake_simulate_denied_without_logistics_flag(app, monkeypatch, require_real_db):
    """POST /api/logistics/intake/simulate ("Simulează eveniment" button) is
    browser-facing -> now gated. A caller lacking can_access_logistics must
    get 403, and (since the gate runs before apply_event) no vehicle is
    created."""
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID, can_access_logistics=False)
    r = client.post('/api/logistics/intake/simulate')
    assert r.status_code == 403


def test_intake_shared_secret_post_unaffected_by_logistics_flag(app, monkeypatch, require_real_db):
    """POST /api/logistics/intake/events (the real jarvis-alpha feed, SAME
    path as the gated browser GET above) never reads current_user at all --
    it's gated by a shared secret, not a session, and must stay reachable
    regardless of can_access_logistics. Confirmed with NO login/permission
    state whatsoever (no current_user monkeypatch here), using the explicit
    dev/test auth bypass."""
    monkeypatch.setenv('LOGISTICS_INTAKE_ALLOW_UNAUTH', '1')
    monkeypatch.delenv('LOGISTICS_INTAKE_SECRET', raising=False)

    marker_code = 'TEST-PERMISSION-GATE-INTAKE-MARKER'

    def _delete_marker_rows():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_intake_events WHERE code = %s', (marker_code,))
            conn.commit()
        finally:
            release_db(conn)

    _delete_marker_rows()  # defensive: wipe any leftover row from a crashed prior run
    try:
        client = app.test_client()
        r = client.post('/api/logistics/intake/events', json={
            'order_ref': 'AW-PERMISSION-GATE', 'code': marker_code,
            'event_ts': 1732600000, 'payload': {'company_id': TEST_COMPANY_ID},
        })
        assert r.status_code == 200
    finally:
        _delete_marker_rows()


def test_intake_mapping_shared_secret_unaffected_by_logistics_flag(app, monkeypatch, require_real_db):
    """GET /api/logistics/intake/mapping (the published mapping jarvis-alpha
    reads) is the other shared-secret route -- also never reads current_user
    and must stay reachable regardless of can_access_logistics. With the
    dev/test bypass and a valid company_id it returns 200 (not 401/403)."""
    monkeypatch.setenv('LOGISTICS_INTAKE_ALLOW_UNAUTH', '1')
    monkeypatch.delenv('LOGISTICS_INTAKE_SECRET', raising=False)

    client = app.test_client()
    r = client.get('/api/logistics/intake/mapping', query_string={'company_id': TEST_COMPANY_ID})
    assert r.status_code == 200


# ── Backfill: can_access_logistics mirrors can_access_carpark ──────────

_SENTINEL_ROLE = '__TEST_LOGISTICS_BACKFILL_SENTINEL__'


def _sentinel_role_cleanup():
    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute('DELETE FROM roles WHERE name = %s', (_SENTINEL_ROLE,))
        conn.commit()
    finally:
        release_db(conn)


def test_backfill_sets_can_access_logistics_true_when_carpark_true(require_real_db):
    """The no-lockout guarantee: a role with can_access_carpark=True must
    come out of create_schema_logistics() with can_access_logistics=True
    too -- even if it was explicitly FALSE beforehand. Uses a throwaway
    sentinel role (never touches the real Admin/Manager/User/Viewer rows)."""
    from migrations.domains.schema_logistics import create_schema_logistics

    _sentinel_role_cleanup()  # defensive
    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute(
            'INSERT INTO roles (name, can_access_carpark, can_access_logistics) '
            'VALUES (%s, TRUE, FALSE) RETURNING id',
            (_SENTINEL_ROLE,),
        )
        role_id = cur.fetchone()['id']
        conn.commit()

        create_schema_logistics(conn, cur)  # idempotent -- safe to re-run

        cur.execute(
            'SELECT can_access_carpark, can_access_logistics FROM roles WHERE id = %s',
            (role_id,),
        )
        row = cur.fetchone()
        assert row['can_access_carpark'] is True
        assert row['can_access_logistics'] is True
    finally:
        _sentinel_role_cleanup()
        release_db(conn)


def test_backfill_sets_can_access_logistics_false_when_carpark_false(require_real_db):
    """The mirror runs both directions: a role with can_access_carpark=False
    must come out with can_access_logistics=False too, even if it was
    explicitly TRUE beforehand (proves this is an unconditional sync, not a
    one-way TRUE-only flip)."""
    from migrations.domains.schema_logistics import create_schema_logistics

    _sentinel_role_cleanup()  # defensive
    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute(
            'INSERT INTO roles (name, can_access_carpark, can_access_logistics) '
            'VALUES (%s, FALSE, TRUE) RETURNING id',
            (_SENTINEL_ROLE,),
        )
        role_id = cur.fetchone()['id']
        conn.commit()

        create_schema_logistics(conn, cur)  # idempotent -- safe to re-run

        cur.execute(
            'SELECT can_access_carpark, can_access_logistics FROM roles WHERE id = %s',
            (role_id,),
        )
        row = cur.fetchone()
        assert row['can_access_carpark'] is False
        assert row['can_access_logistics'] is False
    finally:
        _sentinel_role_cleanup()
        release_db(conn)
