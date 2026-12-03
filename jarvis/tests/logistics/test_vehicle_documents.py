"""logistics_vehicle_documents — logistics-own documents on the Fișa (file in
Spaces or an external link), shown next to the read-only CarPark documents.
Repo tests + Flask upload/delete routes (Spaces monkeypatched).

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_vehicle_documents.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import io  # noqa: E402

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.document_repository import LogisticsDocumentRepository  # noqa: E402
from logistics.services.vehicle_detail import build_vehicle_detail  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_OTHER_COMPANY = 990055


def _seed_vehicle():
    return LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-DOC-1', 'model': 'Audi A4', 'company_id': TEST_COMPANY_ID,
    })['id']


def test_create_list_delete_document(require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    repo = LogisticsDocumentRepository()
    row = repo.create({
        'vehicle_id': vid, 'company_id': TEST_COMPANY_ID, 'document_type': 'talon',
        'title': 'Talon', 'file_url': 'logistics/vehicles/1/x.pdf', 'mime_type': 'application/pdf',
    })
    assert row['document_type'] == 'talon'
    assert any(r['id'] == row['id'] for r in repo.list_by_vehicle(vid))
    assert repo.delete(row['id']) == 1


# ── Routes + aggregate (Spaces monkeypatched) ──

class _FakeUser:
    def __init__(self, company_id):
        self.id = 9
        self.company_id = company_id
        self.can_access_logistics = True
        self.can_access_settings = False
        self.is_authenticated = True
        self.name = 'Doc Tester'
        self.email = 'doc@example.com'


@pytest.fixture
def app():
    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True
    return flask_app


def _client_as(app, monkeypatch, company_id):
    monkeypatch.setattr(vehicles_routes, 'current_user', _FakeUser(company_id))
    return app.test_client()


def test_document_link_mode_create_and_aggregate_presigned(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(f'/api/logistics/vehicles/{vid}/documents', json={
        'document_type': 'talon', 'title': 'Talon', 'file_url': 'https://drive.example/talon',
    })
    assert r.status_code == 201
    detail = build_vehicle_detail(vid)
    doc = detail['logistics_documents'][0]
    # http(s) link passes presign through unchanged
    assert doc['file_url'] == 'https://drive.example/talon'


def test_document_expires_on_persisted_and_in_aggregate(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(f'/api/logistics/vehicles/{vid}/documents', json={
        'document_type': 'itp', 'title': 'ITP', 'file_url': 'https://drive.example/itp',
        'expires_on': '2027-01-15',
    })
    assert r.status_code == 201
    detail = build_vehicle_detail(vid)
    assert detail['logistics_documents'][0]['expires_on'] == '2027-01-15'


def test_document_upload_mode_stores_spaces_key(app, monkeypatch, require_real_db, logistics_cleanup):
    import logistics.routes.documents as docs_routes
    monkeypatch.setattr(docs_routes.spaces_service, 'is_enabled', lambda: True)
    monkeypatch.setattr(docs_routes.spaces_service, 'upload',
                        lambda data, key, content_type, acl='private': key)
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(
        f'/api/logistics/vehicles/{vid}/documents',
        data={'document_type': 'civ', 'title': 'CIV',
              'file': (io.BytesIO(b'%PDF-1.4 fake'), 'civ.pdf')},
        content_type='multipart/form-data',
    )
    assert r.status_code == 201
    doc = r.get_json()['document']
    assert doc['file_url'].startswith(f'logistics/vehicles/{vid}/')
    assert doc['file_url'].endswith('civ.pdf')


def test_document_upload_orphan_cleanup_on_db_failure(app, monkeypatch, require_real_db, logistics_cleanup):
    import logistics.routes.documents as docs_routes
    deleted = {}
    monkeypatch.setattr(docs_routes.spaces_service, 'is_enabled', lambda: True)
    monkeypatch.setattr(docs_routes.spaces_service, 'upload',
                        lambda data, key, content_type, acl='private': key)
    monkeypatch.setattr(docs_routes.spaces_service, 'delete',
                        lambda key: deleted.setdefault('key', key))

    def _boom(self, data):
        raise RuntimeError('db down')
    monkeypatch.setattr(LogisticsDocumentRepository, 'create', _boom)

    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(
        f'/api/logistics/vehicles/{vid}/documents',
        data={'document_type': 'civ', 'file': (io.BytesIO(b'x'), 'civ.pdf')},
        content_type='multipart/form-data',
    )
    assert r.status_code == 500
    assert 'key' in deleted  # the orphaned Spaces object was cleaned up


def test_document_link_mode_rejects_bare_storage_key(app, monkeypatch, require_real_db, logistics_cleanup):
    """Security: link mode must only accept an external http(s) URL. A bare
    object-storage key would otherwise be presigned (reading an arbitrary
    private object) and deletable — an IDOR. Server keys come from upload mode."""
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(f'/api/logistics/vehicles/{vid}/documents', json={
        'document_type': 'talon', 'file_url': 'carpark/vehicles/999/secret.pdf',
    })
    assert r.status_code == 400
    # nothing persisted
    assert LogisticsDocumentRepository().list_by_vehicle(vid) == []


def test_document_upload_rejects_oversized_file(app, monkeypatch, require_real_db, logistics_cleanup):
    import logistics.routes.documents as docs_routes
    monkeypatch.setattr(docs_routes.spaces_service, 'is_enabled', lambda: True)
    monkeypatch.setattr(docs_routes, '_MAX_UPLOAD_BYTES', 16)  # tiny cap for the test
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(
        f'/api/logistics/vehicles/{vid}/documents',
        data={'document_type': 'civ', 'file': (io.BytesIO(b'x' * 64), 'big.pdf')},
        content_type='multipart/form-data',
    )
    assert r.status_code == 413
    assert LogisticsDocumentRepository().list_by_vehicle(vid) == []  # nothing stored


def test_document_write_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()  # vehicle in TEST_COMPANY_ID
    client = _client_as(app, monkeypatch, _OTHER_COMPANY)
    r = client.post(f'/api/logistics/vehicles/{vid}/documents', json={
        'document_type': 'talon', 'file_url': 'https://x'})
    assert r.status_code == 403


def test_document_delete_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    other = LogisticsDocumentRepository().create({
        'vehicle_id': vid, 'company_id': _OTHER_COMPANY, 'document_type': 'talon',
        'file_url': 'https://x'})
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    assert client.delete(f'/api/logistics/documents/{other["id"]}').status_code == 403
