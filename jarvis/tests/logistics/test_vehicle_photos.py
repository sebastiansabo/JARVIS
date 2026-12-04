"""logistics_vehicle_photos — the Fișă photo gallery (logistics-own uploads).

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_vehicle_photos.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import io  # noqa: E402

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.photo_repository import PhotoRepository  # noqa: E402
from logistics.services.vehicle_detail import build_vehicle_detail  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_OTHER_COMPANY = 990055


class _FakeUser:
    def __init__(self, company_id):
        self.id = 3
        self.company_id = company_id
        self.can_access_logistics = True
        self.can_access_settings = False
        self.is_authenticated = True
        self.name = 'Photo Tester'
        self.email = 'photo@example.com'


@pytest.fixture
def app():
    a = Flask(__name__)
    a.register_blueprint(logistics_bp)
    a.config['TESTING'] = True
    a.config['LOGIN_DISABLED'] = True
    return a


def _client_as(app, monkeypatch, company_id):
    monkeypatch.setattr(vehicles_routes, 'current_user', _FakeUser(company_id))
    return app.test_client()


def _seed_vehicle():
    return LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-PH-1', 'model': 'Audi A4', 'company_id': TEST_COMPANY_ID})['id']


def _enable_spaces(monkeypatch):
    from logistics.routes import _uploads
    monkeypatch.setattr(_uploads.spaces_service, 'is_enabled', lambda: True)
    monkeypatch.setattr(_uploads.spaces_service, 'upload', lambda d, k, ct, acl='private': k)


def test_photo_repo_crud(require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    repo = PhotoRepository()
    row = repo.create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID,
                       'url': 'logistics/vehicles/1/x.jpg', 'caption': 'Față'})
    assert row['caption'] == 'Față'
    assert any(r['id'] == row['id'] for r in repo.list_by_vehicle(vid))
    assert repo.delete(row['id']) == 1


def test_photo_upload_own_company_and_aggregate(app, monkeypatch, require_real_db, logistics_cleanup):
    _enable_spaces(monkeypatch)
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(f'/api/logistics/vehicles/{vid}/photos',
                    data={'caption': 'Față', 'file': (io.BytesIO(b'img-bytes'), 'fata.jpg')},
                    content_type='multipart/form-data')
    assert r.status_code == 201
    detail = build_vehicle_detail(vid)
    assert detail['logistics_photos'][0]['url'].startswith('logistics/vehicles/')
    assert detail['logistics_photos'][0]['caption'] == 'Față'


def test_photo_upload_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    _enable_spaces(monkeypatch)
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, _OTHER_COMPANY)
    r = client.post(f'/api/logistics/vehicles/{vid}/photos',
                    data={'file': (io.BytesIO(b'x'), 'x.jpg')}, content_type='multipart/form-data')
    assert r.status_code == 403


def test_photo_delete_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    other = PhotoRepository().create({'vehicle_id': vid, 'company_id': _OTHER_COMPANY,
                                      'url': 'logistics/vehicles/1/x.jpg'})
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    assert client.delete(f'/api/logistics/photos/{other["id"]}').status_code == 403


def test_photo_set_cover_enforces_single_cover(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    repo = PhotoRepository()
    a = repo.create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID, 'url': 'logistics/vehicles/1/a.jpg'})
    b = repo.create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID, 'url': 'logistics/vehicles/1/b.jpg'})
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)

    assert client.post(f'/api/logistics/photos/{a["id"]}/cover').status_code == 200
    covers = {r['id']: r['is_cover'] for r in repo.list_by_vehicle(vid)}
    assert covers[a['id']] and not covers[b['id']]

    # choosing another cover clears the previous one — never two covers
    assert client.post(f'/api/logistics/photos/{b["id"]}/cover').status_code == 200
    covers = {r['id']: r['is_cover'] for r in repo.list_by_vehicle(vid)}
    assert covers[b['id']] and not covers[a['id']]


def test_photo_set_cover_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    other = PhotoRepository().create({'vehicle_id': vid, 'company_id': _OTHER_COMPANY,
                                      'url': 'logistics/vehicles/1/x.jpg'})
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    assert client.post(f'/api/logistics/photos/{other["id"]}/cover').status_code == 403
