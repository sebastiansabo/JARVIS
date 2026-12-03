"""logistics_vehicle_damages — structured damage records on the Fișă.

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_vehicle_damages.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import io  # noqa: E402

import pytest  # noqa: E402
from flask import Flask  # noqa: E402

from logistics import logistics_bp  # noqa: E402
import logistics.routes.vehicles as vehicles_routes  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.damage_repository import DamageRepository  # noqa: E402
from logistics.services.vehicle_detail import build_vehicle_detail  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_OTHER_COMPANY = 990055


class _FakeUser:
    def __init__(self, company_id):
        self.id = 4
        self.company_id = company_id
        self.can_access_logistics = True
        self.can_access_settings = False
        self.is_authenticated = True
        self.name = 'Damage Tester'
        self.email = 'damage@example.com'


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
        'order_ref': 'AW-DMG-1', 'model': 'Audi A4', 'company_id': TEST_COMPANY_ID})['id']


def test_damage_repo_crud(require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    repo = DamageRepository()
    row = repo.create({'vehicle_id': vid, 'company_id': TEST_COMPANY_ID,
                       'zone': 'Bara față', 'description': 'Zgârietură', 'severity': 'ușoară'})
    assert row['zone'] == 'Bara față' and row['severity'] == 'ușoară'
    assert any(r['id'] == row['id'] for r in repo.list_by_vehicle(vid))
    assert repo.delete(row['id']) == 1


def test_damage_create_own_company_and_aggregate(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(f'/api/logistics/vehicles/{vid}/damages',
                    data={'zone': 'Ușă stânga', 'description': 'Lovitură', 'severity': 'medie'})
    assert r.status_code == 201
    detail = build_vehicle_detail(vid)
    assert detail['logistics_damages'][0]['zone'] == 'Ușă stânga'
    assert detail['logistics_damages'][0]['photo_url'] is None


def test_damage_create_with_photo_sets_photo_url(app, monkeypatch, require_real_db, logistics_cleanup):
    from logistics.routes import _uploads
    monkeypatch.setattr(_uploads.spaces_service, 'is_enabled', lambda: True)
    monkeypatch.setattr(_uploads.spaces_service, 'upload', lambda d, k, ct, acl='private': k)
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post(f'/api/logistics/vehicles/{vid}/damages',
                    data={'zone': 'Capotă', 'severity': 'mare', 'file': (io.BytesIO(b'img'), 'd.jpg')},
                    content_type='multipart/form-data')
    assert r.status_code == 201
    assert r.get_json()['damage']['photo_url'].startswith('logistics/vehicles/')


def test_damage_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    client = _client_as(app, monkeypatch, _OTHER_COMPANY)
    r = client.post(f'/api/logistics/vehicles/{vid}/damages', data={'zone': 'x', 'severity': 'ușoară'})
    assert r.status_code == 403


def test_damage_delete_blocked_for_other_company(app, monkeypatch, require_real_db, logistics_cleanup):
    vid = _seed_vehicle()
    other = DamageRepository().create({'vehicle_id': vid, 'company_id': _OTHER_COMPANY, 'zone': 'x'})
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    assert client.delete(f'/api/logistics/damages/{other["id"]}').status_code == 403
