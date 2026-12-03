"""POST /api/integrations/business-control/carpark/finances — auth, validation, envelope.

Mirrors test_facturare_route.py: a fresh Flask app with the integrations blueprint,
LOGIN_DISABLED, and monkeypatched current_user / _has_business_control_access / _repo.
"""
import os
os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')
import database  # noqa: F401  prime the import graph before core.integrations

import pytest
from flask import Flask

import core.integrations.routes_carpark as routes_carpark
from core.integrations import integrations_bp

URL = "/api/integrations/business-control/carpark/finances"


class FakeUser:
    def __init__(self, authed=True, active=True, uid=42):
        self.id = uid
        self.is_authenticated = authed
        self.is_active = active


def _client(monkeypatch, user, has_perm):
    app = Flask(__name__)
    app.register_blueprint(integrations_bp)
    app.config['TESTING'] = True
    app.config['LOGIN_DISABLED'] = True
    monkeypatch.setattr(routes_carpark, 'current_user', user)
    monkeypatch.setattr(routes_carpark, '_has_business_control_access', lambda u: has_perm)
    return app.test_client()


@pytest.fixture
def client_unauth(monkeypatch):
    return _client(monkeypatch, FakeUser(authed=False), False)


@pytest.fixture
def client_noperm(monkeypatch):
    return _client(monkeypatch, FakeUser(), False)


@pytest.fixture
def client_ok(monkeypatch):
    return _client(monkeypatch, FakeUser(), True)


def test_requires_auth(client_unauth):
    assert client_unauth.post(URL, json={"vins": ["X"]}).status_code == 401


def test_forbidden_without_permission(client_noperm):
    assert client_noperm.post(URL, json={"vins": ["X"]}).status_code == 403


def test_bad_body_returns_400(client_ok):
    assert client_ok.post(URL, json={}).status_code == 400                 # missing vins
    assert client_ok.post(URL, json={"vins": "X"}).status_code == 400      # not a list
    assert client_ok.post(URL, json={"vins": [123]}).status_code == 400    # non-string entry


def test_over_cap_returns_400(client_ok):
    assert client_ok.post(URL, json={"vins": [str(i) for i in range(1001)]}).status_code == 400


def test_happy_path_envelope(client_ok, monkeypatch):
    monkeypatch.setattr(routes_carpark._repo, "by_vins", lambda vins: [
        {"id": 1, "vin": "WP1ZZZ9YZKDA61517", "nr_stoc": "GW2436", "company_id": 11,
         "sale_price": 61000, "sale_date": "2026-10-14", "acquisition_currency": "EUR",
         "purchase_price_net": 48000, "purchase_vat_rate": 21}])
    monkeypatch.setattr(routes_carpark._repo, "cost_totals_by_type",
                        lambda ids: [{"vehicle_id": 1, "cost_type": "repair", "total_eur": 1200.0}])
    monkeypatch.setattr(routes_carpark._repo, "revenue_totals_by_type",
                        lambda ids: [{"vehicle_id": 1, "revenue_type": "rental", "total_eur": 800.0}])
    body = client_ok.post(URL, json={"vins": ["WP1ZZZ9YZKDA61517", "NOPE0000000000001"]}).get_json()
    assert body["success"] is True
    r = body["results"][0]
    assert r["vin"] == "WP1ZZZ9YZKDA61517" and r["nr_stoc"] == "GW2436"
    assert r["expenses"]["total_eur"] == 49200.0
    assert r["income"]["total_eur"] == 61800.0
    assert r["profit_eur"] == 12600.0
    assert body["not_found"] == ["NOPE0000000000001"]
