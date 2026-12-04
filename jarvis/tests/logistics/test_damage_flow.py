"""Task 4 — CMR damage lifecycle (R7/R8/R9): on a damaged reception a claim
task (to the importer) and a repair task (to Service) are created and the
sales advisor is notified; the claim status is tracked; the repair can only
be closed by a Service-group member; and an open CMR repair is detectable
(the `reparatie` readiness blocker, consumed in Task 6).

DB-backed via the shared logistics conftest; seeds under company_id=990002.
"""
import uuid

import pytest

from database import get_cursor, get_db, release_db
from logistics.repositories.damage_repository import DamageRepository
from logistics.repositories.document_repository import LogisticsDocumentRepository
from logistics.repositories.group_repository import GroupRepository
from logistics.repositories.location_repository import LocationRepository, PositionRepository
from logistics.repositories.photo_repository import PhotoRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services.intake import apply_event
from logistics.services.moves import MoveError, move_task

from .conftest import TEST_COMPANY_ID


@pytest.fixture
def bay(require_real_db):
    lr, pr = LocationRepository(), PositionRepository()
    s = uuid.uuid4().hex[:8]
    loc = lr.create_location({'name': 'Y', 'code': f'TST-DF-{s}', 'company_id': TEST_COMPANY_ID})
    pos = pr.create_position({'location_id': loc['id'], 'code': f'A-DF-{s}', 'company_id': TEST_COMPANY_ID})
    try:
        yield pos
    finally:
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_positions WHERE id = %s', (pos['id'],))
            cur.execute('DELETE FROM logistics_locations WHERE id = %s', (loc['id'],))
            conn.commit()
        finally:
            release_db(conn)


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


def _confirm_damaged_reception(bay, order_ref, vin, sales_user_id=None):
    payload = {'company_id': TEST_COMPANY_ID, 'vin': vin, 'destinatie': 'Intern'}
    if sales_user_id is not None:
        payload['sales_user_id'] = sales_user_id
    created = apply_event({'order_ref': order_ref, 'code': 'Transport in derulare',
                           'event_ts': 1000, 'payload': payload})
    vehicle_id = created['vehicle_id']
    task = TaskRepository().get_open_reception_task(vehicle_id)
    cmr = LogisticsDocumentRepository().create({
        'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
        'document_type': 'cmr', 'title': 'CMR', 'file_url': 'k.pdf'})
    damage = DamageRepository().create({
        'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID, 'zone': 'Ușă',
        'description': 'lovitură', 'severity': 'minor', 'source': 'Daună CMR'})
    for i in range(2):
        PhotoRepository().create({'vehicle_id': vehicle_id, 'company_id': TEST_COMPANY_ID,
                                  'url': f'p{i}.jpg', 'damage_id': damage['id']})
    ctx = {'reception': {'vin': vin, 'location_id': bay['location_id'], 'position_id': bay['id'],
                         'keys': 1, 'condition': 'Cu daună', 'cmr_document_id': cmr['id'],
                         'checklist': [{'item': 'ext', 'done': True}], 'has_damage': True},
           'actor': 'Receiver'}
    move_task(task['id'], 'Finalizat', ctx)
    return vehicle_id, damage['id']


def test_cmr_damage_creates_claim_and_repair_tasks(require_real_db, bay, logistics_cleanup, monkeypatch):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_group', lambda *a, **k: [])

    vehicle_id, _ = _confirm_damaged_reception(bay, 'AW-DF-01', 'WVWZZZ1KZAW001001')
    tasks = TaskRepository().list_tasks({'vehicle_id': vehicle_id})
    steps = {t.get('flow_step') for t in tasks}
    assert 'damage_claim' in steps
    assert 'damage_repair' in steps


def test_cmr_damage_notifies_sales_when_set(require_real_db, bay, logistics_cleanup, monkeypatch):
    import logistics.services.notifications as notif
    user_calls = []
    monkeypatch.setattr(notif, 'notify_user', lambda user_id, title, **k: user_calls.append(user_id))
    monkeypatch.setattr(notif, 'notify_group', lambda *a, **k: [])

    _confirm_damaged_reception(bay, 'AW-DF-02', 'WVWZZZ1KZAW001002', sales_user_id=77)
    assert 77 in user_calls


def test_cmr_damage_notifies_dispo_when_no_sales(require_real_db, bay, groups_cleanup, logistics_cleanup, monkeypatch):
    import logistics.services.notifications as notif
    group_calls = []
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: user_fail())
    monkeypatch.setattr(notif, 'notify_group',
                        lambda company_id, group_name, **k: group_calls.append(group_name))

    def user_fail():
        raise AssertionError('notify_user must not be called when no sales advisor is linked')

    _confirm_damaged_reception(bay, 'AW-DF-03', 'WVWZZZ1KZAW001003')  # no sales_user_id
    assert 'Dispo' in group_calls


def test_patch_claim_updates_status_and_history(require_real_db, bay, logistics_cleanup, monkeypatch):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_group', lambda *a, **k: [])
    vehicle_id, damage_id = _confirm_damaged_reception(bay, 'AW-DF-04', 'WVWZZZ1KZAW001004')

    import logistics.routes.damages as damages_routes
    import logistics.routes.vehicles as vehicles_routes
    from flask import Flask
    from logistics import logistics_bp

    class U:
        company_id = TEST_COMPANY_ID
        can_access_logistics = True
        id = 3
        name = 'Logistician'
        is_authenticated = True
    monkeypatch.setattr(vehicles_routes, 'current_user', U())
    monkeypatch.setattr(damages_routes, 'current_user', U())
    app = Flask(__name__)
    app.register_blueprint(logistics_bp)
    app.config['LOGIN_DISABLED'] = True
    client = app.test_client()

    r = client.patch(f'/api/logistics/damages/{damage_id}/claim',
                     json={'claim_status': 'Trimis la importator', 'claim_notes': 'dosar #12'})
    assert r.status_code == 200
    refreshed = DamageRepository().get_by_id(damage_id)
    assert refreshed['claim_status'] == 'Trimis la importator'
    assert refreshed['claim_notes'] == 'dosar #12'
    assert refreshed['claim_sent_at'] is not None


def test_repair_close_requires_service_member(require_real_db, bay, groups_cleanup, logistics_cleanup, monkeypatch):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_group', lambda *a, **k: [])
    vehicle_id, damage_id = _confirm_damaged_reception(bay, 'AW-DF-05', 'WVWZZZ1KZAW001005')

    repair_task = next(t for t in TaskRepository().list_tasks({'vehicle_id': vehicle_id})
                       if t.get('flow_step') == 'damage_repair')

    # A non-Service actor cannot close the repair.
    with pytest.raises(MoveError) as excinfo:
        move_task(repair_task['id'], 'Finalizat', {'actor': 'Nobody', 'actor_user_id': 404})
    assert excinfo.value.code == 'repair_requires_service'

    # A Service-group member can.
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Service', [900])
    move_task(repair_task['id'], 'Finalizat', {'actor': 'Mechanic', 'actor_user_id': 900})
    refreshed = DamageRepository().get_by_id(damage_id)
    assert refreshed['repair_status'] == 'Închisă'
    assert refreshed['repair_closed_by'] == 900


def test_has_open_cmr_repair_until_closed(require_real_db, bay, groups_cleanup, logistics_cleanup, monkeypatch):
    import logistics.services.notifications as notif
    monkeypatch.setattr(notif, 'notify_user', lambda *a, **k: None)
    monkeypatch.setattr(notif, 'notify_group', lambda *a, **k: [])
    vehicle_id, damage_id = _confirm_damaged_reception(bay, 'AW-DF-06', 'WVWZZZ1KZAW001006')

    repo = DamageRepository()
    assert repo.has_open_cmr_repair(vehicle_id) is True

    repair_task = next(t for t in TaskRepository().list_tasks({'vehicle_id': vehicle_id})
                       if t.get('flow_step') == 'damage_repair')
    GroupRepository().replace_members(TEST_COMPANY_ID, 'Service', [900])
    move_task(repair_task['id'], 'Finalizat', {'actor': 'Mechanic', 'actor_user_id': 900})

    assert repo.has_open_cmr_repair(vehicle_id) is False
