"""Tests for the Parc cross-company tenant switcher ("Toate Companiile").

Three layers:
  1. `company_scope_clause` — pure, no DB: the single/multi/all/none/fail-closed
     SQL-fragment logic every read repo shares.
  2. Repository scoping — real DB: list_vehicles across TWO companies proves a
     single-company scope isolates tenants, a company_ids list unions them,
     None sees every company, [] sees nothing.
  3. Route resolution — Flask: Admin + `?company_id=all` aggregates every
     company; a non-Admin is pinned to their own company and 403s on a
     company they may not act on; GET /companies is scoped the same way.

Runs against localhost/defaultdb (conftest probe). Seeds under TEST_COMPANY_ID
(990002, cleaned by `logistics_cleanup`) and a second sentinel 990003 (cleaned
by the local `other_company_cleanup` fixture).

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb \
        venv/bin/python -m pytest jarvis/tests/logistics/test_tenant_scope.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_cursor, get_db, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories._scope import _NO_SCOPE, company_scope_clause  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_OTHER_COMPANY_ID = 990003


# ── Layer 1: pure SQL-fragment logic ──

def test_company_scope_clause_single_company():
    clause, params = company_scope_clause('v.company_id', 11)
    assert clause == 'v.company_id = %s'
    assert params == [11]


def test_company_scope_clause_multi_company_in():
    clause, params = company_scope_clause('v.company_id', None, [11, 16])
    assert clause == 'v.company_id IN (%s, %s)'
    assert params == [11, 16]


def test_company_scope_clause_all_companies_none():
    # None (Admin 'Toate Companiile') -> no restriction.
    clause, params = company_scope_clause('v.company_id', None, None)
    assert clause == '1 = 1'
    assert params == []


def test_company_scope_clause_empty_list_blocks_everything():
    clause, params = company_scope_clause('v.company_id', None, [])
    assert clause == '1 = 0'
    assert params == []


def test_company_scope_clause_fails_closed_without_scope():
    # No company_id AND no company_ids -> never an unscoped full-table read.
    clause, params = company_scope_clause('v.company_id', None, _NO_SCOPE)
    assert clause == '1 = 0'
    assert params == []


# ── Layer 2: repository scoping across two companies ──

@pytest.fixture
def other_company_cleanup(require_real_db):
    """`logistics_cleanup` only clears TEST_COMPANY_ID; this file also seeds
    under _OTHER_COMPANY_ID, so own its teardown."""
    yield
    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute('DELETE FROM logistics_vehicles WHERE company_id = %s', (_OTHER_COMPANY_ID,))
        conn.commit()
    finally:
        release_db(conn)


@pytest.fixture
def two_company_fleet(require_real_db, logistics_cleanup, other_company_cleanup):
    repo = LogisticsVehicleRepository()
    a = repo.create_vehicle({'order_ref': 'AW-SCOPE-A', 'destinatie': 'Intern',
                             'company_id': TEST_COMPANY_ID})
    b = repo.create_vehicle({'order_ref': 'AW-SCOPE-B', 'destinatie': 'Intern',
                             'company_id': _OTHER_COMPANY_ID})
    return {'repo': repo, 'a': a, 'b': b}


def _order_refs(rows):
    return {r['comanda'] for r in rows}


def test_single_company_scope_isolates_tenant(two_company_fleet):
    rows = two_company_fleet['repo'].list_vehicles({'company_id': TEST_COMPANY_ID})
    refs = _order_refs(rows)
    assert 'AW-SCOPE-A' in refs
    assert 'AW-SCOPE-B' not in refs  # the other tenant must not leak


def test_company_ids_list_unions_tenants(two_company_fleet):
    rows = two_company_fleet['repo'].list_vehicles(
        {'company_ids': [TEST_COMPANY_ID, _OTHER_COMPANY_ID]})
    refs = _order_refs(rows)
    assert {'AW-SCOPE-A', 'AW-SCOPE-B'} <= refs


def test_company_ids_none_sees_every_company(two_company_fleet):
    rows = two_company_fleet['repo'].list_vehicles({'company_ids': None})
    refs = _order_refs(rows)
    assert {'AW-SCOPE-A', 'AW-SCOPE-B'} <= refs


def test_company_ids_empty_sees_nothing(two_company_fleet):
    rows = two_company_fleet['repo'].list_vehicles({'company_ids': []})
    assert _order_refs(rows) == set()


# ── Layer 3: route resolution ──

class _FakeUser:
    def __init__(self, company_id, is_admin=False, user_id=1):
        self.id = user_id
        self.company_id = company_id
        self.can_access_logistics = True
        self.can_access_settings = is_admin
        self.is_authenticated = True
        self.name = 'Scope Tester'
        self.email = 'scope@example.com'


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


def test_admin_all_companies_aggregates_every_tenant(app, monkeypatch, two_company_fleet):
    client = _client_as(app, monkeypatch, _FakeUser(TEST_COMPANY_ID, is_admin=True))
    r = client.get('/api/logistics/vehicles?company_id=all')
    assert r.status_code == 200
    refs = {v['comanda'] for v in r.get_json()['vehicles']}
    # Admin 'all' -> _all_companies_scope None -> every company; both seeded
    # tenants are visible at once.
    assert {'AW-SCOPE-A', 'AW-SCOPE-B'} <= refs


def test_non_admin_scoped_to_own_company(app, monkeypatch, two_company_fleet):
    # No company_id param -> falls back to the user's own company.
    monkeypatch.setattr(vehicles_routes, 'get_actable_company_ids', lambda _uid: {TEST_COMPANY_ID})
    client = _client_as(app, monkeypatch, _FakeUser(TEST_COMPANY_ID, is_admin=False))
    r = client.get('/api/logistics/vehicles')
    assert r.status_code == 200
    refs = {v['comanda'] for v in r.get_json()['vehicles']}
    assert 'AW-SCOPE-A' in refs
    assert 'AW-SCOPE-B' not in refs


def test_non_admin_cannot_read_unpermitted_company(app, monkeypatch, two_company_fleet):
    # Non-admin in 990002 asks for 990003's register explicitly -> 403.
    monkeypatch.setattr(vehicles_routes, 'get_actable_company_ids', lambda _uid: {TEST_COMPANY_ID})
    client = _client_as(app, monkeypatch, _FakeUser(TEST_COMPANY_ID, is_admin=False))
    r = client.get(f'/api/logistics/vehicles?company_id={_OTHER_COMPANY_ID}')
    assert r.status_code == 403


def test_companies_endpoint_scoped_to_actable_set(app, monkeypatch, require_real_db):
    monkeypatch.setattr(vehicles_routes, 'get_actable_company_ids', lambda _uid: {TEST_COMPANY_ID})
    client = _client_as(app, monkeypatch, _FakeUser(TEST_COMPANY_ID, is_admin=False))
    r = client.get('/api/logistics/companies')
    assert r.status_code == 200
    ids = {c['id'] for c in r.get_json()['companies']}
    # A non-admin only ever sees companies in their actable set.
    assert ids <= {TEST_COMPANY_ID}
