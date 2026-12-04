"""Reception damage branch (R5/R6, Task 2): a car received 'Cu daună' must
carry at least one CMR-damage record with overview + detail photos (>= 2),
else the confirm is rejected. On success the CMR damages are opened for repair
and queued for the importer claim, inside the same reception transaction, and
the reception_confirmed history row records has_damage.

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import uuid

import pytest

from database import get_cursor, get_db, release_db
from logistics.repositories.damage_repository import DamageRepository
from logistics.repositories.document_repository import LogisticsDocumentRepository
from logistics.repositories.history_repository import HistoryRepository
from logistics.repositories.location_repository import LocationRepository, PositionRepository
from logistics.repositories.photo_repository import PhotoRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services.intake import apply_event
from logistics.services.moves import MoveError, move_task

from .conftest import TEST_COMPANY_ID


@pytest.fixture
def bay(require_real_db):
    location_repo = LocationRepository()
    position_repo = PositionRepository()
    suffix = uuid.uuid4().hex[:8]
    location = location_repo.create_location({
        'name': 'Test Yard (damage)', 'code': f'TST-DMG-{suffix}', 'company_id': TEST_COMPANY_ID,
    })
    position = position_repo.create_position({
        'location_id': location['id'], 'code': f'A-DMG-{suffix}', 'company_id': TEST_COMPANY_ID,
    })
    try:
        yield position
    finally:
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_positions WHERE id = %s', (position['id'],))
            cur.execute('DELETE FROM logistics_locations WHERE id = %s', (location['id'],))
            conn.commit()
        finally:
            release_db(conn)


def _vehicle_and_task(order_ref):
    created = apply_event({
        'order_ref': order_ref, 'code': 'Transport in derulare', 'event_ts': 1000,
        'payload': {'company_id': TEST_COMPANY_ID, 'destinatie': 'Intern'},
    })
    task = TaskRepository().get_open_reception_task(created['vehicle_id'])
    return created['vehicle_id'], task


def _seed_cmr_doc(vehicle_id):
    doc = LogisticsDocumentRepository().create({
        'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
        'document_type': 'cmr', 'title': 'CMR', 'file_url': 'k.pdf',
    })
    return doc['id']


def _cmr_damage_with_photos(vehicle_id, n_photos):
    damage = DamageRepository().create({
        'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
        'zone': 'Portieră stânga', 'description': 'Zgârietură', 'severity': 'minor',
        'source': 'Daună CMR',
    })
    photo_repo = PhotoRepository()
    for i in range(n_photos):
        photo_repo.create({
            'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
            'url': f'logistics/vehicles/{vehicle_id}/dmg-{i}.jpg', 'damage_id': damage['id'],
        })
    return damage


def _damage_ctx(location_id, position_id, cmr_id):
    return {
        'reception': {
            'vin': 'WVWZZZ1KZAW000777',
            'location_id': location_id, 'position_id': position_id,
            'keys': 1, 'condition': 'Cu daună',
            'cmr_document_id': cmr_id,
            'checklist': [{'item': 'Verificare exterior', 'done': True}],
            'has_damage': True,
        },
    }


def test_damage_reception_rejected_without_two_photos(require_real_db, bay, logistics_cleanup):
    """A 'Cu daună' reception whose CMR damage has only one photo is rejected
    (needs overview + detail) — nothing is written."""
    vehicle_id, task = _vehicle_and_task('AW-DMG-01')
    cmr_id = _seed_cmr_doc(vehicle_id)
    _cmr_damage_with_photos(vehicle_id, n_photos=1)  # only one photo

    with pytest.raises(MoveError) as excinfo:
        move_task(task['id'], 'Finalizat', _damage_ctx(bay['location_id'], bay['id'], cmr_id))
    assert excinfo.value.code == 'reception_damage_incomplete'

    assert TaskRepository().get_task_by_id(task['id'])['status'] == 'De făcut'
    assert LogisticsVehicleRepository().get_vehicle_by_id(vehicle_id)['etapa_parc'] == 'În tranzit'


def test_damage_reception_rejected_without_any_cmr_damage(require_real_db, bay, logistics_cleanup):
    """A 'Cu daună' reception with no CMR-sourced damage at all is rejected."""
    vehicle_id, task = _vehicle_and_task('AW-DMG-02')
    cmr_id = _seed_cmr_doc(vehicle_id)
    # A non-CMR damage with two photos does NOT satisfy the gate.
    other = DamageRepository().create({
        'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
        'zone': 'Capotă', 'description': 'x', 'severity': 'minor', 'source': 'Altă daună',
    })
    PhotoRepository().create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                              'url': 'a.jpg', 'damage_id': other['id']})
    PhotoRepository().create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                              'url': 'b.jpg', 'damage_id': other['id']})

    with pytest.raises(MoveError) as excinfo:
        move_task(task['id'], 'Finalizat', _damage_ctx(bay['location_id'], bay['id'], cmr_id))
    assert excinfo.value.code == 'reception_damage_incomplete'


def test_photo_rejects_foreign_damage_id(require_real_db, logistics_cleanup, monkeypatch):
    """IDOR guard: linking a photo to a damage_id that isn't on this vehicle /
    the caller's company is rejected (before any upload)."""
    from flask import Flask
    from logistics import logistics_bp
    import logistics.routes.vehicles as vehicles_routes
    import logistics.routes.photos as photos_routes

    other_company = 990003
    foreign_vehicle = LogisticsVehicleRepository().create_vehicle(
        {'order_ref': 'AW-DMG-IDOR-OTHER', 'company_id': other_company})
    foreign = DamageRepository().create({'vehicle_id': foreign_vehicle['id'], 'company_id': other_company,
                                         'zone': 'x', 'source': 'Daună CMR'})
    try:
        vehicle_id, _ = _vehicle_and_task('AW-DMG-IDOR')

        class U:
            company_id = TEST_COMPANY_ID
            can_access_logistics = True
            id = 1
            name = 'U'
            is_authenticated = True
        monkeypatch.setattr(vehicles_routes, 'current_user', U())
        monkeypatch.setattr(photos_routes, 'current_user', U())
        app = Flask(__name__); app.register_blueprint(logistics_bp); app.config['LOGIN_DISABLED'] = True

        r = app.test_client().post(
            f'/api/logistics/vehicles/{vehicle_id}/photos',
            data={'damage_id': str(foreign['id'])}, content_type='multipart/form-data')
        assert r.status_code == 400
        assert r.get_json()['error'] == 'Daună invalidă'
    finally:
        DamageRepository().delete(foreign['id'])
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_vehicles WHERE company_id = %s', (other_company,))
            conn.commit()
        finally:
            release_db(conn)


def test_damage_reception_opens_repair_and_claim(require_real_db, bay, logistics_cleanup):
    """A complete 'Cu daună' reception confirms AND, in the same transaction,
    opens each CMR damage for repair + queues the importer claim; the
    reception_confirmed history row records has_damage=True."""
    vehicle_id, task = _vehicle_and_task('AW-DMG-03')
    cmr_id = _seed_cmr_doc(vehicle_id)
    damage = _cmr_damage_with_photos(vehicle_id, n_photos=2)

    result = move_task(task['id'], 'Finalizat', _damage_ctx(bay['location_id'], bay['id'], cmr_id))
    assert result['status'] == 'Finalizat'

    refreshed = DamageRepository().get_by_id(damage['id'])
    assert refreshed['repair_status'] == 'Deschisă'
    assert refreshed['claim_status'] == 'De trimis'

    history = HistoryRepository().list_history_for_vehicle(vehicle_id)
    reception_rows = [h for h in history if h['event_type'] == 'reception_confirmed']
    assert len(reception_rows) == 1
    assert reception_rows[0]['new_value']['has_damage'] is True
