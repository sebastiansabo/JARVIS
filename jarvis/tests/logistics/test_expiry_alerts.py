"""Daily document-expiry alert — the pure query + formatting (the scheduler send
is best-effort and not unit-tested here).

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_expiry_alerts.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from datetime import date, timedelta  # noqa: E402

from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.document_repository import LogisticsDocumentRepository  # noqa: E402
from logistics.services.expiry_alerts import find_expiring_documents, build_alert_html  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402


def test_find_expiring_documents_filters_and_groups(require_real_db, logistics_cleanup):
    v = LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-EXP-1', 'model': 'Audi A4', 'company_id': TEST_COMPANY_ID})
    drepo = LogisticsDocumentRepository()
    base = {'vehicle_id': v['id'], 'company_id': TEST_COMPANY_ID, 'file_url': 'https://x'}
    drepo.create({**base, 'document_type': 'itp', 'title': 'ITP expirat', 'expires_on': (date.today() - timedelta(days=1)).isoformat()})
    drepo.create({**base, 'document_type': 'rca', 'title': 'RCA curând', 'expires_on': (date.today() + timedelta(days=10)).isoformat()})
    drepo.create({**base, 'document_type': 'far', 'title': 'Peste un an', 'expires_on': (date.today() + timedelta(days=90)).isoformat()})
    drepo.create({**base, 'document_type': 'none', 'title': 'Fără expirare'})  # no expires_on

    groups = find_expiring_documents(warn_days=30)
    assert TEST_COMPANY_ID in groups
    titles = {d['title'] for d in groups[TEST_COMPANY_ID]}
    assert titles == {'ITP expirat', 'RCA curând'}  # only expired + expiring, not far-future/no-expiry
    assert len(groups[TEST_COMPANY_ID]) == 2
    # each row carries the car identity for the email
    assert all('AW-EXP-1' == d['order_ref'] for d in groups[TEST_COMPANY_ID])


def test_build_alert_html_lists_documents(require_real_db, logistics_cleanup):
    v = LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-EXP-2', 'model': 'A6', 'company_id': TEST_COMPANY_ID})
    LogisticsDocumentRepository().create({
        'vehicle_id': v['id'], 'company_id': TEST_COMPANY_ID, 'document_type': 'itp',
        'title': 'ITP', 'file_url': 'https://x', 'expires_on': (date.today() - timedelta(days=2)).isoformat()})
    html = build_alert_html(find_expiring_documents(warn_days=30)[TEST_COMPANY_ID])
    assert 'AW-EXP-2' in html
    assert 'ITP' in html


# ── recipient resolution: DB notification setting first, env var fallback ──

def test_resolve_recipients_prefers_db_setting(monkeypatch):
    from logistics.services import expiry_alerts
    monkeypatch.setattr(expiry_alerts.NotificationRepository, 'get_settings',
                        lambda self: {'logistics_alert_recipients': 'a@x.com, b@x.com'})
    monkeypatch.setenv('LOGISTICS_ALERT_RECIPIENTS', 'ignored@x.com')
    assert expiry_alerts._resolve_recipients() == ['a@x.com', 'b@x.com']


def test_resolve_recipients_falls_back_to_env(monkeypatch):
    from logistics.services import expiry_alerts
    monkeypatch.setattr(expiry_alerts.NotificationRepository, 'get_settings', lambda self: {})
    monkeypatch.setenv('LOGISTICS_ALERT_RECIPIENTS', 'c@x.com')
    assert expiry_alerts._resolve_recipients() == ['c@x.com']


def test_resolve_recipients_empty_when_neither_set(monkeypatch):
    from logistics.services import expiry_alerts
    monkeypatch.setattr(expiry_alerts.NotificationRepository, 'get_settings', lambda self: {})
    monkeypatch.delenv('LOGISTICS_ALERT_RECIPIENTS', raising=False)
    assert expiry_alerts._resolve_recipients() == []
