"""Group editor route + the delivery-surface permission decorator (Task 1).

  - PUT /api/logistics/groups/<group>/members : full logistics access
    required; replaces the group's membership with own-company users only.
  - delivery_surface_required : accepts can_access_logistics OR
    can_request_delivery (D7). Neither -> 403.

Auth mirrors test_permission_gate.py: a minimal Flask app with logistics_bp,
LOGIN_DISABLED, and current_user monkeypatched in logistics.routes.vehicles
(where logistics_required / delivery_surface_required / _user_company_id all
live). The own-company user set is monkeypatched on the route's user repo so
the test needn't seed the shared `users` table.
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from database import get_db, get_cursor, release_db  # noqa: E402
from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
import logistics.routes.users as users_routes  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402


class _FakeUser:
    def __init__(self, company_id, can_access_logistics=False, can_request_delivery=False):
        self.company_id = company_id
        self.can_access_logistics = can_access_logistics
        self.can_request_delivery = can_request_delivery
        self.id = 1
        self.name = 'Test User'
        self.is_authenticated = True


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True

    # Throwaway route exercising the delivery-surface decorator in isolation.
    @vehicles_routes.delivery_surface_required
    def _probe():
        return 'ok', 200

    flask_app.add_url_rule('/_t/delivery', '_t_delivery', _probe)
    return flask_app


@pytest.fixture
def groups_cleanup(require_real_db):
    def _wipe():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_group_members WHERE company_id = %s', (TEST_COMPANY_ID,))
            conn.commit()
        finally:
            release_db(conn)
    _wipe()
    yield
    _wipe()


def _as(app, monkeypatch, **flags):
    monkeypatch.setattr(vehicles_routes, 'current_user', _FakeUser(TEST_COMPANY_ID, **flags))
    return app.test_client()


# ── delivery_surface_required ────────────────────────────────────────────

def test_delivery_surface_allows_logistics_flag(app, monkeypatch):
    client = _as(app, monkeypatch, can_access_logistics=True)
    assert client.get('/_t/delivery').status_code == 200


def test_delivery_surface_allows_request_delivery_flag(app, monkeypatch):
    client = _as(app, monkeypatch, can_request_delivery=True)
    assert client.get('/_t/delivery').status_code == 200


def test_delivery_surface_denied_without_either_flag(app, monkeypatch):
    client = _as(app, monkeypatch)
    assert client.get('/_t/delivery').status_code == 403


# ── PUT /api/logistics/groups/<group>/members ────────────────────────────

def test_groups_put_denied_without_logistics_flag(app, monkeypatch):
    client = _as(app, monkeypatch, can_request_delivery=True)  # delivery-only is NOT enough
    r = client.put('/api/logistics/groups/Dispo/members', json={'user_ids': [101]})
    assert r.status_code == 403


def test_groups_put_rejects_unknown_group(app, monkeypatch, require_real_db):
    client = _as(app, monkeypatch, can_access_logistics=True)
    r = client.put('/api/logistics/groups/Nonsens/members', json={'user_ids': []})
    assert r.status_code == 400


def test_groups_put_replaces_membership_with_own_company_users(app, monkeypatch, groups_cleanup):
    monkeypatch.setattr(
        users_routes._user_repo, 'list_by_company',
        lambda company_id: [{'id': 101}, {'id': 102}],
    )
    client = _as(app, monkeypatch, can_access_logistics=True)
    r = client.put('/api/logistics/groups/Dispo/members', json={'user_ids': [101, 102]})
    assert r.status_code == 200
    body = r.get_json()
    assert {m['user_id'] for m in body['members']} == {101, 102}


def test_groups_put_rejects_foreign_company_user(app, monkeypatch, groups_cleanup):
    monkeypatch.setattr(
        users_routes._user_repo, 'list_by_company',
        lambda company_id: [{'id': 101}],
    )
    client = _as(app, monkeypatch, can_access_logistics=True)
    r = client.put('/api/logistics/groups/Dispo/members', json={'user_ids': [101, 999]})
    assert r.status_code == 400
