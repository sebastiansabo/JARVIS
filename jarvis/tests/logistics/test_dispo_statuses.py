"""Task 5c (D1) — the configurable Dispo-status catalog + role map.

Covers DispoStatusRepository (catalog replace keeps order / is idempotent /
tenant-isolated; role map get/set; `missing_in_dispo` derivation;
status->role resolution) and the three routes: the shared-secret
`PUT /intake/statuses`, and the browser-facing `GET /dispo-statuses` +
`PUT /dispo-statuses/map`. `GET /intake/mapping` now also returns status_map.

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
import logistics.routes.dispo_statuses as dispo_routes  # noqa: E402
from logistics.repositories.dispo_status_repository import DispoStatusRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_repo = DispoStatusRepository()
_OTHER_COMPANY = 990009
_SECRET = 'test-intake-secret'


class _FakeUser:
    def __init__(self, company_id=TEST_COMPANY_ID, can_access_logistics=True):
        self.company_id = company_id
        self.can_access_logistics = can_access_logistics
        self.can_request_delivery = True
        self.id = 50
        self.name = 'Admin'
        self.email = 'a@example.com'
        self.is_authenticated = True


@pytest.fixture
def app():
    a = Flask(__name__)
    a.register_blueprint(logistics_bp)
    a.config['LOGIN_DISABLED'] = True
    return a


@pytest.fixture
def client(app, monkeypatch):
    user = _FakeUser()
    monkeypatch.setattr(vehicles_routes, 'current_user', user)
    monkeypatch.setattr(dispo_routes, 'current_user', user, raising=False)
    import flask_login
    monkeypatch.setattr(flask_login, 'current_user', user, raising=False)
    return app.test_client()


@pytest.fixture
def intake_secret(monkeypatch):
    monkeypatch.setenv('LOGISTICS_INTAKE_SECRET', _SECRET)
    return _SECRET


@pytest.fixture(autouse=True)
def _clean_other_company(require_real_db):
    """conftest.logistics_cleanup only clears TEST_COMPANY_ID; the cross-tenant
    tests also seed _OTHER_COMPANY, so clear that here."""
    from database import get_cursor, get_db, release_db
    def _wipe():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            for t in ('logistics_dispo_statuses', 'logistics_dispo_status_map'):
                cur.execute(f'DELETE FROM {t} WHERE company_id = %s', (_OTHER_COMPANY,))
            conn.commit()
        finally:
            release_db(conn)
    _wipe()
    yield
    _wipe()


# ── repository ──────────────────────────────────────────────────────────────

def test_replace_catalog_keeps_order_and_is_idempotent(require_real_db, logistics_cleanup):
    _repo.replace_catalog(TEST_COMPANY_ID, ['C', 'A', 'B'])
    assert _repo.get_catalog(TEST_COMPANY_ID) == ['C', 'A', 'B']
    # Idempotent full replace — second identical push leaves the same order.
    _repo.replace_catalog(TEST_COMPANY_ID, ['C', 'A', 'B'])
    assert _repo.get_catalog(TEST_COMPANY_ID) == ['C', 'A', 'B']
    # A new list fully replaces, drops empties/dupes.
    assert _repo.replace_catalog(TEST_COMPANY_ID, ['X', '', 'Y', 'X']) == ['X', 'Y']
    assert _repo.get_catalog(TEST_COMPANY_ID) == ['X', 'Y']


def test_catalog_is_tenant_isolated(require_real_db, logistics_cleanup):
    _repo.replace_catalog(TEST_COMPANY_ID, ['Mine'])
    _repo.replace_catalog(_OTHER_COMPANY, ['Theirs'])
    assert _repo.get_catalog(TEST_COMPANY_ID) == ['Mine']
    assert _repo.get_catalog(_OTHER_COMPANY) == ['Theirs']


def test_role_map_set_get_and_resolution(require_real_db, logistics_cleanup):
    _repo.set_role_statuses(TEST_COMPANY_ID, 'intrare_flux', ['În tranzit către dealer'])
    _repo.set_role_statuses(TEST_COMPANY_ID, 'stoc_curtici', ['Intrare Curtici'])
    m = _repo.get_role_map(TEST_COMPANY_ID)
    assert m['intrare_flux'] == ['În tranzit către dealer']
    assert m['stoc_curtici'] == ['Intrare Curtici']
    assert m['livrat_dealer'] == []
    assert _repo.get_role_for_status(TEST_COMPANY_ID, 'În tranzit către dealer') == 'intrare_flux'
    assert _repo.get_role_for_status(TEST_COMPANY_ID, 'Intrare Curtici') == 'stoc_curtici'
    assert _repo.get_role_for_status(TEST_COMPANY_ID, 'Necunoscut') is None


def test_set_role_statuses_rejects_unknown_role(require_real_db, logistics_cleanup):
    with pytest.raises(ValueError):
        _repo.set_role_statuses(TEST_COMPANY_ID, 'nonsense', ['X'])


def test_missing_in_dispo_flags_mapped_status_absent_from_catalog(require_real_db, logistics_cleanup):
    _repo.replace_catalog(TEST_COMPANY_ID, ['În tranzit către dealer'])
    _repo.set_role_statuses(TEST_COMPANY_ID, 'intrare_flux', ['În tranzit către dealer'])
    assert _repo.missing_in_dispo(TEST_COMPANY_ID) == []
    # Catalog shrinks (feed stopped publishing the status) — the map keeps it,
    # and it's surfaced as missing_in_dispo.
    _repo.replace_catalog(TEST_COMPANY_ID, ['Altceva'])
    assert _repo.get_role_map(TEST_COMPANY_ID)['intrare_flux'] == ['În tranzit către dealer']
    assert _repo.missing_in_dispo(TEST_COMPANY_ID) == ['În tranzit către dealer']


# ── PUT /intake/statuses (shared-secret) ──────────────────────────────────────

def test_put_intake_statuses_requires_secret(app, logistics_cleanup, intake_secret):
    c = app.test_client()
    r = c.put('/api/logistics/intake/statuses',
              json={'company_id': TEST_COMPANY_ID, 'statuses': ['A']})
    assert r.status_code == 401


def test_put_intake_statuses_503_when_unconfigured(app, logistics_cleanup, monkeypatch):
    monkeypatch.delenv('LOGISTICS_INTAKE_SECRET', raising=False)
    monkeypatch.delenv('LOGISTICS_INTAKE_ALLOW_UNAUTH', raising=False)
    c = app.test_client()
    r = c.put('/api/logistics/intake/statuses',
              json={'company_id': TEST_COMPANY_ID, 'statuses': ['A']})
    assert r.status_code == 503


def test_put_intake_statuses_replaces_catalog(app, logistics_cleanup, intake_secret):
    c = app.test_client()
    r = c.put('/api/logistics/intake/statuses',
              headers={'X-Intake-Secret': _SECRET},
              json={'company_id': TEST_COMPANY_ID, 'statuses': ['În tranzit către dealer', 'Livrat dealer']})
    assert r.status_code == 200
    assert r.get_json()['statuses'] == ['În tranzit către dealer', 'Livrat dealer']
    assert _repo.get_catalog(TEST_COMPANY_ID) == ['În tranzit către dealer', 'Livrat dealer']


def test_put_intake_statuses_rejects_bad_body(app, logistics_cleanup, intake_secret):
    c = app.test_client()
    r = c.put('/api/logistics/intake/statuses', headers={'X-Intake-Secret': _SECRET},
              json={'company_id': 'x', 'statuses': ['A']})
    assert r.status_code == 400
    r = c.put('/api/logistics/intake/statuses', headers={'X-Intake-Secret': _SECRET},
              json={'company_id': TEST_COMPANY_ID, 'statuses': 'notalist'})
    assert r.status_code == 400


# ── browser-facing GET /dispo-statuses + PUT /dispo-statuses/map ──────────────

def test_get_dispo_statuses_returns_catalog_map_and_missing(client, logistics_cleanup):
    _repo.replace_catalog(TEST_COMPANY_ID, ['A', 'B'])
    _repo.set_role_statuses(TEST_COMPANY_ID, 'intrare_flux', ['C'])  # C not in catalog
    r = client.get('/api/logistics/dispo-statuses')
    assert r.status_code == 200
    body = r.get_json()
    assert body['catalog'] == ['A', 'B']
    assert body['status_map']['intrare_flux'] == ['C']
    assert body['missing_in_dispo'] == ['C']


def test_put_dispo_status_map_sets_role(client, logistics_cleanup):
    r = client.put('/api/logistics/dispo-statuses/map',
                   json={'role': 'livrat_dealer', 'statuses': ['Livrat dealer']})
    assert r.status_code == 200
    assert r.get_json()['status_map']['livrat_dealer'] == ['Livrat dealer']
    assert _repo.get_role_map(TEST_COMPANY_ID)['livrat_dealer'] == ['Livrat dealer']


def test_put_dispo_status_map_rejects_unknown_role(client, logistics_cleanup):
    r = client.put('/api/logistics/dispo-statuses/map', json={'role': 'bogus', 'statuses': []})
    assert r.status_code == 400


# ── GET /intake/mapping now includes status_map ───────────────────────────────

def test_intake_mapping_includes_status_map(app, logistics_cleanup, intake_secret):
    _repo.set_role_statuses(TEST_COMPANY_ID, 'intrare_flux', ['În tranzit către dealer'])
    c = app.test_client()
    r = c.get(f'/api/logistics/intake/mapping?company_id={TEST_COMPANY_ID}',
              headers={'X-Intake-Secret': _SECRET})
    assert r.status_code == 200
    body = r.get_json()
    assert 'rules' in body
    assert body['status_map']['intrare_flux'] == ['În tranzit către dealer']
