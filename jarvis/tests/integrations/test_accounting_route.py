"""GET /exists + POST insert for the accounting invoice agent-API — auth, validation, envelope.

Mirrors tests/integrations/test_facturare_route.py: a fresh Flask app with the
integrations blueprint, LOGIN_DISABLED, a fake InvoiceRepository, and the
X-API-Key gate driven by the ACCOUNTING_AGENT_API_KEY env var.
"""
import os
os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')
import database  # noqa: F401  prime the import graph before core.integrations (avoids the core.* cold-import cycle)

import pytest
from flask import Flask

import core.integrations.routes_accounting as ra
from core.integrations import integrations_bp

EXISTS = "/api/integrations/accounting/invoices/exists"
INSERT = "/api/integrations/accounting/invoices"


class FakeRepo:
    def __init__(self, exists=False, existing=None, save_id=777, save_exc=None):
        self._exists = exists
        self._existing = existing
        self._save_id = save_id
        self._save_exc = save_exc
        self.save_called = False
        self.saved_kwargs = None

    def check_number_exists(self, invoice_number, exclude_id=None):
        if self._exists:
            return {'exists': True, 'invoice': self._existing or {
                'id': 1, 'supplier': 'X', 'invoice_number': invoice_number,
                'invoice_date': '2026-01-01', 'invoice_value': 10.0, 'currency': 'RON'}}
        return {'exists': False, 'invoice': None}

    def save(self, **kwargs):
        self.save_called = True
        self.saved_kwargs = kwargs
        if self._save_exc:
            raise self._save_exc
        return self._save_id


def _client(monkeypatch, repo, key='k'):
    app = Flask(__name__)
    app.register_blueprint(integrations_bp)
    app.config['TESTING'] = True
    app.config['LOGIN_DISABLED'] = True
    monkeypatch.setattr(ra, '_invoice_repo', repo)
    if key is None:
        monkeypatch.delenv('ACCOUNTING_AGENT_API_KEY', raising=False)
    else:
        monkeypatch.setenv('ACCOUNTING_AGENT_API_KEY', key)
    return app.test_client()


def _insert_body(**over):
    body = {'supplier': 'ACME SRL', 'invoice_number': 'INV-9',
            'invoice_date': '2026-12-09', 'invoice_value': '500'}
    body.update(over)
    return body


def test_exists_requires_key(monkeypatch):
    c = _client(monkeypatch, FakeRepo(), key='k')
    assert c.get(EXISTS + "?invoice_number=INV-1").status_code == 401
    assert c.get(EXISTS + "?invoice_number=INV-1",
                 headers={'X-API-Key': 'wrong'}).status_code == 401


def test_service_disabled_when_unset(monkeypatch):
    # 403, NOT 503: DigitalOcean App Platform replaces any origin-503 with its own
    # "failed to forward" outage page, so a disabled feature must not use 503.
    c = _client(monkeypatch, FakeRepo(), key=None)
    assert c.get(EXISTS + "?invoice_number=INV-1",
                 headers={'X-API-Key': 'anything'}).status_code == 403


def test_exists_missing_param(monkeypatch):
    c = _client(monkeypatch, FakeRepo(), key='k')
    assert c.get(EXISTS, headers={'X-API-Key': 'k'}).status_code == 400


def test_exists_true(monkeypatch):
    repo = FakeRepo(exists=True, existing={
        'id': 5, 'supplier': 'ACME', 'invoice_number': 'INV-1',
        'invoice_date': '2026-12-09', 'invoice_value': 100.0, 'currency': 'RON'})
    c = _client(monkeypatch, repo, key='k')
    r = c.get(EXISTS + "?invoice_number=INV-1", headers={'X-API-Key': 'k'})
    assert r.status_code == 200
    body = r.get_json()
    assert body['exists'] is True
    assert body['invoice']['id'] == 5


def test_exists_false(monkeypatch):
    c = _client(monkeypatch, FakeRepo(exists=False), key='k')
    r = c.get(EXISTS + "?invoice_number=NOPE", headers={'X-API-Key': 'k'})
    assert r.status_code == 200
    body = r.get_json()
    assert body['exists'] is False
    assert body['invoice'] is None


def test_insert_happy(monkeypatch):
    repo = FakeRepo(exists=False, save_id=777)
    c = _client(monkeypatch, repo, key='k')
    r = c.post(INSERT, headers={'X-API-Key': 'k'}, json=_insert_body())
    assert r.status_code == 201
    body = r.get_json()
    assert body['success'] is True
    assert body['invoice_id'] == 777
    assert body['invoice']['invoice_number'] == 'INV-9'
    assert repo.save_called is True


def test_insert_validation_400(monkeypatch):
    repo = FakeRepo()
    c = _client(monkeypatch, repo, key='k')
    body = _insert_body()
    del body['invoice_value']
    r = c.post(INSERT, headers={'X-API-Key': 'k'}, json=body)
    assert r.status_code == 400
    assert repo.save_called is False


def test_insert_duplicate_precheck_409(monkeypatch):
    repo = FakeRepo(exists=True, existing={
        'id': 3, 'supplier': 'ACME', 'invoice_number': 'INV-9',
        'invoice_date': '2026-12-09', 'invoice_value': 100.0, 'currency': 'RON'})
    c = _client(monkeypatch, repo, key='k')
    r = c.post(INSERT, headers={'X-API-Key': 'k'}, json=_insert_body())
    assert r.status_code == 409
    assert r.get_json()['existing']['id'] == 3
    assert repo.save_called is False


def test_insert_duplicate_race_409(monkeypatch):
    # The real InvoiceRepository.save translates the UNIQUE violation into this
    # ValueError (invoice_repository.py:164) — the backstop must recognise it.
    exc = ValueError('Invoice INV-9 already exists in database')
    repo = FakeRepo(exists=False, save_exc=exc)
    c = _client(monkeypatch, repo, key='k')
    r = c.post(INSERT, headers={'X-API-Key': 'k'}, json=_insert_body())
    assert r.status_code == 409
    assert repo.save_called is True


def test_exists_non_ascii_key(monkeypatch):
    # A non-ASCII X-API-Key must be rejected cleanly (401), not crash (500).
    c = _client(monkeypatch, FakeRepo(), key='k')
    r = c.get(EXISTS + "?invoice_number=INV-1", headers={'X-API-Key': 'café'})
    assert r.status_code == 401
