# jarvis/tests/carpark/test_autovit_routes_auth.py
"""Autovit connector route authorization.

Mirrors the Shopify connector's gating: account-config writes (save/delete/
test-connection) require admin (can_access_settings); the read endpoints
(list/get/status/adverts) require CarPark access. Before this, every endpoint
was only @api_login_required, so any authenticated user could create/delete
dealer accounts (which store credentials) or trigger credential-using calls.
"""
import os
os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')
import pytest
from flask import Flask
import core.utils.api_helpers as api_helpers
import carpark.routes.vehicles as vehicles_mod
from carpark.connectors.autovit import autovit_bp
import carpark.connectors.autovit.routes as routes_mod


class AdminUser:
    is_authenticated = True; id = 1; name = 'Admin'; company_id = 10
    can_access_carpark = True; can_edit_carpark = True
    can_view_carpark_finance = True; can_access_settings = True


class NoSettingsUser:
    # A CarPark manager WITHOUT admin: may read, must not manage accounts.
    is_authenticated = True; id = 2; name = 'Mgr'; company_id = 10
    can_access_carpark = True; can_edit_carpark = True
    can_view_carpark_finance = True; can_access_settings = False


class NoCarparkUser:
    # Authenticated but no CarPark access at all.
    is_authenticated = True; id = 3; name = 'Other'; company_id = 10
    can_access_carpark = False; can_edit_carpark = False
    can_view_carpark_finance = False; can_access_settings = False


def _set_user(monkeypatch, user):
    # admin_required / api_login_required read current_user from api_helpers;
    # carpark_required reads it from the vehicles module; the route bodies read
    # the autovit routes module's own import. Patch all three.
    monkeypatch.setattr(api_helpers, 'current_user', user)
    monkeypatch.setattr(vehicles_mod, 'current_user', user)
    monkeypatch.setattr(routes_mod, 'current_user', user)


@pytest.fixture
def client():
    app = Flask(__name__)
    app.register_blueprint(autovit_bp)
    app.config['TESTING'] = True
    return app.test_client()


# ── writes require admin (can_access_settings) ──

def test_save_account_forbidden_without_settings(client, monkeypatch):
    _set_user(monkeypatch, NoSettingsUser())
    r = client.post('/autovit/api/config',
                    json={'email': 'a@b.c', 'client_id': 'x',
                          'client_secret': 's', 'password': 'p'})
    assert r.status_code == 403


def test_delete_account_forbidden_without_settings(client, monkeypatch):
    _set_user(monkeypatch, NoSettingsUser())
    r = client.delete('/autovit/api/config/5')
    assert r.status_code == 403


def test_test_connection_forbidden_without_settings(client, monkeypatch):
    _set_user(monkeypatch, NoSettingsUser())
    r = client.post('/autovit/api/test-connection', json={'account_id': 5})
    assert r.status_code == 403


# ── reads require CarPark access ──

def test_get_accounts_forbidden_without_carpark(client, monkeypatch):
    _set_user(monkeypatch, NoCarparkUser())
    r = client.get('/autovit/api/config')
    assert r.status_code == 403


def test_get_account_forbidden_without_carpark(client, monkeypatch):
    _set_user(monkeypatch, NoCarparkUser())
    r = client.get('/autovit/api/config/5')
    assert r.status_code == 403


def test_get_status_forbidden_without_carpark(client, monkeypatch):
    _set_user(monkeypatch, NoCarparkUser())
    r = client.get('/autovit/api/status')
    assert r.status_code == 403


def test_get_adverts_forbidden_without_carpark(client, monkeypatch):
    _set_user(monkeypatch, NoCarparkUser())
    r = client.get('/autovit/api/accounts/5/adverts')
    assert r.status_code == 403


# ── positive paths: proper permissions reach the handler ──

def test_get_accounts_allows_carpark_user(client, monkeypatch):
    _set_user(monkeypatch, NoSettingsUser())  # carpark access, no admin
    monkeypatch.setattr(routes_mod._repo, 'get_all_by_type', lambda t: [])
    r = client.get('/autovit/api/config')
    assert r.status_code == 200 and r.get_json()['success'] is True


def test_get_status_allows_carpark_user(client, monkeypatch):
    _set_user(monkeypatch, NoSettingsUser())
    monkeypatch.setattr(routes_mod._repo, 'get_all_by_type', lambda t: [])
    r = client.get('/autovit/api/status')
    assert r.status_code == 200 and r.get_json()['success'] is True


def test_save_account_allows_admin(client, monkeypatch):
    _set_user(monkeypatch, AdminUser())
    monkeypatch.setattr(routes_mod._repo, 'save',
                        lambda ctype, name, status='disconnected', config=None, credentials=None: 7)
    monkeypatch.setattr(routes_mod._repo, 'get',
                        lambda cid: {'id': 7, 'connector_type': 'autovit', 'name': 'a@b.c',
                                     'config': {'email': 'a@b.c'}, 'credentials': {'client_id': 'x'},
                                     'status': 'disconnected'})
    r = client.post('/autovit/api/config',
                    json={'email': 'a@b.c', 'client_id': 'x',
                          'client_secret': 's', 'password': 'p'})
    assert r.status_code == 201 and r.get_json()['success'] is True


# ── publish: auth-block fails fast with 503 + Retry-After (Task 4) ─────────
#
# `service.republish_vehicle` (Task 3) now reports an Autovit auth-block via
# `auth_blocked`/`retry_after` in its failure dict instead of a plain
# success=False. Before this test, the route collapsed EVERY failure
# (including an auth-block) into a flat 502 — the browser would then wait
# out DigitalOcean's ~60s gateway timeout on an Autovit call that was never
# going to succeed, surfacing as a confusing 504 instead of a fast, actionable
# 503+Retry-After. `republish_vehicle` is patched directly on the routes
# module (imported there via `from .service import republish_vehicle`), so
# this exercises only the route's translation of the result dict — not the
# service internals (covered by test_autovit_service.py).
#
# `publish` stacks flask_login's real `@login_required` (imported directly
# into routes.py) in front of `@carpark_edit_required`, unlike every other
# route in this file (which only use the home-grown `admin_required`/
# `carpark_required` that read a monkeypatched plain `current_user` object).
# The real `@login_required` walks flask_login's LocalProxy, which needs
# either a registered login_manager or `LOGIN_DISABLED` — hence a dedicated
# app/client fixture pair here (mirrors test_autovit_taxonomy_routes.py's
# `app` fixture) instead of reusing the module's plain `client` fixture.

@pytest.fixture
def publish_client():
    app = Flask(__name__)
    app.register_blueprint(autovit_bp)
    app.config['TESTING'] = True
    app.config['LOGIN_DISABLED'] = True
    return app.test_client()


def _publish_setup(monkeypatch, result):
    """Stub every seam `publish()` touches before calling `republish_vehicle`,
    then stub `republish_vehicle` itself to return `result`."""
    monkeypatch.setattr(routes_mod._repo, 'get',
                        lambda account_id: {'id': account_id, 'connector_type': 'autovit',
                                            'config': {}, 'credentials': {}})
    monkeypatch.setattr(routes_mod._vehicle_repo, 'get_by_id', lambda vid: {'id': vid})
    monkeypatch.setattr(routes_mod._taxonomy_repo, 'get_map', lambda: {})
    monkeypatch.setattr(routes_mod._taxonomy_repo, 'get_cache', lambda: [])
    monkeypatch.setattr(routes_mod._photo_repo, 'urls', lambda vid: [])
    monkeypatch.setattr(routes_mod, 'republish_vehicle', lambda *a, **k: result)


def test_publish_auth_blocked_returns_503_with_retry_after(publish_client, monkeypatch):
    _set_user(monkeypatch, AdminUser())
    _publish_setup(monkeypatch, {'success': False, 'auth_blocked': True,
                                 'retry_after': 240, 'error': routes_mod.AUTH_BLOCK_MSG})
    r = publish_client.post('/autovit/api/accounts/1/publish', json={'vehicle_id': 7})
    assert r.status_code == 503
    assert r.headers['Retry-After'] == '240'
    data = r.get_json()
    assert data['success'] is False
    assert data['auth_blocked'] is True
    assert routes_mod.AUTH_BLOCK_MSG in data['error']


def test_publish_non_auth_failure_still_returns_502(publish_client, monkeypatch):
    """Guard against regressing the existing path: a failure with no
    `auth_blocked` key must keep returning a plain 502 (no Retry-After)."""
    _set_user(monkeypatch, AdminUser())
    _publish_setup(monkeypatch, {'success': False, 'error': 'x'})
    r = publish_client.post('/autovit/api/accounts/1/publish', json={'vehicle_id': 7})
    assert r.status_code == 502
    assert 'Retry-After' not in r.headers
