"""Setări backend APIs — Reguli / Locații / Checklisturi / Îngrijire /
Sincronizare / Utilizatori (Tasks 7-12 backend of the
`2026-11-27-jarvis-parc-workspace` plan).

Route-level tests through the real Flask app, mirroring test_calendar.py's
`_FakeUser` + `current_user` monkeypatch pattern: every Setări route
derives its company via vehicles.py's shared `_user_company_id()` helper,
so patching `current_user` on `logistics.routes.vehicles` alone covers
every route module exercised here.

Runs against localhost/defaultdb via the probe in conftest.py; seeds under
the sentinel `company_id=990002` (TEST_COMPANY_ID) and a second tenant
(990003) to prove every mutate is company-scoped.

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest \
        jarvis/tests/logistics/test_setari_api.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import uuid  # noqa: E402

import pytest  # noqa: E402

from logistics.repositories.care_program_repository import CareProgramRepository  # noqa: E402
from logistics.repositories.checklist_repository import ChecklistRepository  # noqa: E402
from logistics.repositories.intake_event_repository import IntakeEventRepository  # noqa: E402
from logistics.repositories.location_repository import LocationRepository, PositionRepository  # noqa: E402
from logistics.repositories.mapping_rule_repository import MappingRuleRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID, get_cursor, get_db, release_db  # noqa: E402

OTHER_COMPANY_ID = 990003  # a second tenant, used only to prove company-scoping
_COMPANY_IDS = (TEST_COMPANY_ID, OTHER_COMPANY_ID)


@pytest.fixture
def setari_cleanup():
    """Delete every Setări-related sentinel row (both tenants) before and
    after the test; asserts zero rows remain afterwards.

    Vehicles are deleted before positions/locations: logistics_vehicles.
    location_id/position_id have no ON DELETE CASCADE, so a leftover
    vehicle row would FK-block a location/position delete.
    """

    def _delete():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_vehicles WHERE company_id IN (%s, %s)', _COMPANY_IDS)
            cur.execute('DELETE FROM logistics_positions WHERE company_id IN (%s, %s)', _COMPANY_IDS)
            cur.execute('DELETE FROM logistics_locations WHERE company_id IN (%s, %s)', _COMPANY_IDS)
            cur.execute('DELETE FROM logistics_mapping_rules WHERE company_id IN (%s, %s)', _COMPANY_IDS)
            cur.execute('DELETE FROM logistics_checklists WHERE company_id IN (%s, %s)', _COMPANY_IDS)
            cur.execute('DELETE FROM logistics_care_programs WHERE company_id IN (%s, %s)', _COMPANY_IDS)
            cur.execute('DELETE FROM logistics_intake_events WHERE company_id IN (%s, %s)', _COMPANY_IDS)
            conn.commit()
        finally:
            release_db(conn)

    _delete()
    yield
    _delete()

    conn = get_db()
    try:
        cur = get_cursor(conn)
        counts = {}
        for table in (
            'logistics_vehicles', 'logistics_positions', 'logistics_locations',
            'logistics_mapping_rules', 'logistics_checklists',
            'logistics_care_programs', 'logistics_intake_events',
        ):
            cur.execute(f'SELECT COUNT(*) AS cnt FROM {table} WHERE company_id IN (%s, %s)', _COMPANY_IDS)
            counts[table] = cur.fetchone()['cnt']
    finally:
        release_db(conn)
    assert all(v == 0 for v in counts.values()), f'teardown left orphan rows: {counts}'


@pytest.fixture
def setari_users_cleanup():
    """Create sentinel `companies` rows for both tenants, then delete
    everything (users then companies, FK order) before and after.

    `users.company_id` has a FK to `companies(id)` (see
    schema_incremental.py's `ALTER TABLE users ADD COLUMN company_id
    INTEGER REFERENCES companies(id)`) — unlike the logistics_* tables'
    unconstrained `company_id`, a sentinel-company `users` row needs a
    matching `companies` row to satisfy it.
    """

    def _delete():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM users WHERE company_id IN (%s, %s)', _COMPANY_IDS)
            cur.execute('DELETE FROM companies WHERE id IN (%s, %s)', _COMPANY_IDS)
            conn.commit()
        finally:
            release_db(conn)

    def _create_sentinel_companies():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            for company_id in _COMPANY_IDS:
                cur.execute(
                    'INSERT INTO companies (id, company) VALUES (%s, %s) ON CONFLICT (id) DO NOTHING',
                    (company_id, f'TEST SENTINEL CO {company_id}'),
                )
            conn.commit()
        finally:
            release_db(conn)

    _delete()
    _create_sentinel_companies()
    yield
    _delete()


# ── Flask app + fake-login harness (mirrors test_calendar.py) ──────────

class _FakeUser:
    def __init__(self, company_id, user_id=42):
        self.id = user_id
        self.company_id = company_id
        self.name = 'Test Setari User'
        self.email = 'setari@example.com'
        self.is_authenticated = True
        # These tests exercise the Setări business logic, not the
        # permission gate (that's test_permission_gate.py) -- grant access
        # so the real route logic under test is actually reached.
        self.can_access_logistics = True


@pytest.fixture
def app():
    from flask import Flask
    from logistics import logistics_bp

    flask_app = Flask(__name__)
    flask_app.register_blueprint(logistics_bp)
    flask_app.config['TESTING'] = True
    flask_app.config['LOGIN_DISABLED'] = True  # @login_required -> no-op
    return flask_app


def _client_as(app, monkeypatch, company_id):
    import logistics.routes.rules as rules_routes
    import logistics.routes.vehicles as vehicles_routes

    user = _FakeUser(company_id)
    # Every Setări route (rules/locations/checklists/care_programs/
    # intake/users) derives its company via vehicles.py's shared
    # _user_company_id(), which reads `current_user` from its own module
    # namespace -- patching it here is enough for all of them.
    monkeypatch.setattr(vehicles_routes, 'current_user', user)
    # rules.py additionally reads `current_user` directly (Fix C:
    # created_by comes from current_user.id) via its own
    # `from flask_login import current_user` -- that's a separate module
    # attribute from vehicles_routes.current_user above (mirrors
    # test_calendar.py/test_move_route.py's pattern of patching both
    # vehicles_routes and tasks_routes), so it needs its own patch too.
    monkeypatch.setattr(rules_routes, 'current_user', user)
    return app.test_client()


# ── Reguli ───────────────────────────────────────────────────────────

def test_rules_get_seeds_defaults_when_empty_and_is_idempotent(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)

    r = client.get('/api/logistics/rules')
    assert r.status_code == 200
    rules = r.get_json()['rules']
    trigger_codes = {rule['trigger_code'] for rule in rules}
    assert trigger_codes == {'Transport in derulare', 'ETA actualizat'}
    for rule in rules:
        assert rule['company_id'] == TEST_COMPANY_ID
        assert rule['mode'] == 'Simulare'
        assert rule['is_active'] is True
        assert rule['rev'] == 1

    r2 = client.get('/api/logistics/rules')
    assert len(r2.get_json()['rules']) == 2, 'a second GET must not create duplicate seed rows'


def test_rules_seed_is_scoped_per_company(app, monkeypatch, require_real_db, setari_cleanup):
    # Monkeypatching `current_user` replaces shared module state, not a
    # per-client identity -- each client must issue its request
    # immediately after being created, before the next _client_as() call
    # flips the acting company out from under it.
    client_a = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    client_a.get('/api/logistics/rules')

    client_b = _client_as(app, monkeypatch, OTHER_COMPANY_ID)
    client_b.get('/api/logistics/rules')

    rules_a = MappingRuleRepository().list_by_company(TEST_COMPANY_ID)
    rules_b = MappingRuleRepository().list_by_company(OTHER_COMPANY_ID)
    assert len(rules_a) == 2
    assert len(rules_b) == 2
    assert {r['id'] for r in rules_a}.isdisjoint({r['id'] for r in rules_b})


def test_rules_create_requires_trigger_code(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/rules', json={'mode': 'Simulare'})
    assert r.status_code == 400


def test_rules_create_rejects_explicit_null_mode_with_400_not_500(app, monkeypatch, require_real_db, setari_cleanup):
    """logistics_mapping_rules.mode is NOT NULL -- an explicit
    {"mode": null} must be rejected by validation (400), not reach the
    column constraint as an uncaught 500."""
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/rules', json={'trigger_code': 'Custom event', 'mode': None})
    assert r.status_code == 400


def test_rules_create_over_length_trigger_code_returns_400_not_500(app, monkeypatch, require_real_db, setari_cleanup):
    """Fix B (validation -> 400, not 500): logistics_mapping_rules.
    trigger_code is VARCHAR(100) -- a value longer than that must hit
    psycopg2.DataError and be mapped to 400, not an uncaught 500."""
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/rules', json={'trigger_code': 'X' * 150, 'mode': 'Simulare'})
    assert r.status_code == 400
    assert 'error' in r.get_json()


def test_rule_create_sets_created_by_from_session_not_client(app, monkeypatch, require_real_db, setari_cleanup):
    """Fix C (audit integrity): `created_by` must always be the acting
    user's own id (from current_user), never whatever the client sends in
    the body -- a caller trying to forge the audit trail by passing a
    different created_by must have it silently overwritten."""
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/rules', json={
        'trigger_code': 'Custom event', 'mode': 'Simulare', 'created_by': 999999,
    })
    assert r.status_code == 201
    rule = r.get_json()['rule']
    assert rule['created_by'] == 42, 'created_by must come from current_user.id, not the client-sent value'

    persisted = MappingRuleRepository().get(rule['id'], TEST_COMPANY_ID)
    assert persisted['created_by'] == 42


def test_rules_create_update_delete_are_company_scoped(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)

    r = client.post('/api/logistics/rules', json={
        'name': 'Regulă custom', 'trigger_code': 'Custom event', 'mode': 'Simulare', 'actions': {'foo': 'bar'},
    })
    assert r.status_code == 201
    rule = r.get_json()['rule']
    assert rule['company_id'] == TEST_COMPANY_ID
    rule_id = rule['id']

    r_upd = client.put(f'/api/logistics/rules/{rule_id}', json={'mode': 'Activ'})
    assert r_upd.status_code == 200
    assert r_upd.get_json()['rule']['mode'] == 'Activ'

    # Monkeypatching `current_user` replaces shared module state, not a
    # per-client identity -- creating the "other company" client flips
    # *every* client's acting company until re-patched, so the cross-
    # tenant checks must run here, and `client` must be re-established
    # (re-patched back to TEST_COMPANY_ID) before any further use.
    other_client = _client_as(app, monkeypatch, OTHER_COMPANY_ID)
    r_cross_upd = other_client.put(f'/api/logistics/rules/{rule_id}', json={'mode': 'Simulare'})
    assert r_cross_upd.status_code == 404
    r_cross_del = other_client.delete(f'/api/logistics/rules/{rule_id}')
    assert r_cross_del.status_code == 404

    still_there = MappingRuleRepository().get(rule_id, TEST_COMPANY_ID)
    assert still_there is not None
    assert still_there['mode'] == 'Activ', 'the cross-company attempts must not have changed it'

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r_del = client.delete(f'/api/logistics/rules/{rule_id}')
    assert r_del.status_code == 200
    assert MappingRuleRepository().get(rule_id, TEST_COMPANY_ID) is None


# ── Locații ──────────────────────────────────────────────────────────

def test_locations_get_seeds_defaults_when_empty_and_is_idempotent(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)

    r = client.get('/api/logistics/locations')
    assert r.status_code == 200
    locations = r.get_json()['locations']
    names = {loc['name'] for loc in locations}
    assert names == {'Calea Turzii', 'Calea Florești', 'Showroom Audi'}

    by_name = {loc['name']: loc for loc in locations}
    assert {p['code'] for p in by_name['Calea Turzii']['positions']} == {
        'A-01', 'A-02', 'A-03', 'B-01', 'B-02', 'Rampă 1',
    }
    assert {p['code'] for p in by_name['Calea Florești']['positions']} == {'R-01', 'R-02', 'Atelier'}
    assert {p['code'] for p in by_name['Showroom Audi']['positions']} == {'E-01', 'E-02'}
    for loc in locations:
        assert loc['company_id'] == TEST_COMPANY_ID

    r2 = client.get('/api/logistics/locations')
    assert len(r2.get_json()['locations']) == 3, 'a second GET must not create duplicate seed rows'


def test_locations_seed_defaults_do_not_collide_across_companies(app, monkeypatch, require_real_db, setari_cleanup):
    """logistics_locations.code is UNIQUE *globally* (not per company) --
    two different tenants both landing on the identical default-name seed
    list must not collide on it.

    Monkeypatching `current_user` replaces shared module state, not a
    per-client identity -- each client must issue its request immediately
    after being created, before the next _client_as() call flips the
    acting company out from under it.
    """
    client_a = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r_a = client_a.get('/api/logistics/locations')
    assert r_a.status_code == 200
    assert len(r_a.get_json()['locations']) == 3

    client_b = _client_as(app, monkeypatch, OTHER_COMPANY_ID)
    r_b = client_b.get('/api/logistics/locations')
    assert r_b.status_code == 200
    assert len(r_b.get_json()['locations']) == 3

    locations_a = LocationRepository().list_locations(company_id=TEST_COMPANY_ID, active_only=False)
    locations_b = LocationRepository().list_locations(company_id=OTHER_COMPANY_ID, active_only=False)
    assert {loc['id'] for loc in locations_a}.isdisjoint({loc['id'] for loc in locations_b})


def test_locations_create_update_delete_are_company_scoped(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)

    r = client.post('/api/logistics/locations', json={'name': 'Depozit Nou', 'code': f'DEP-{TEST_COMPANY_ID}'})
    assert r.status_code == 201
    location = r.get_json()['location']
    assert location['company_id'] == TEST_COMPANY_ID
    location_id = location['id']

    r_upd = client.put(f'/api/logistics/locations/{location_id}', json={'name': 'Depozit Actualizat'})
    assert r_upd.status_code == 200
    assert r_upd.get_json()['location']['name'] == 'Depozit Actualizat'

    # Monkeypatching `current_user` replaces shared module state, not a
    # per-client identity -- `client` must be re-established (re-patched
    # back to TEST_COMPANY_ID) after the cross-tenant checks below.
    other_client = _client_as(app, monkeypatch, OTHER_COMPANY_ID)
    r_cross_upd = other_client.put(f'/api/logistics/locations/{location_id}', json={'name': 'Hijacked'})
    assert r_cross_upd.status_code == 404
    r_cross_del = other_client.delete(f'/api/logistics/locations/{location_id}')
    assert r_cross_del.status_code == 404

    still_there = LocationRepository().get_location_for_company(location_id, TEST_COMPANY_ID)
    assert still_there is not None
    assert still_there['name'] == 'Depozit Actualizat'

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r_del = client.delete(f'/api/logistics/locations/{location_id}')
    assert r_del.status_code == 200
    assert LocationRepository().get_location_for_company(location_id, TEST_COMPANY_ID) is None


def test_location_update_ignores_company_id_in_patch(app, monkeypatch, require_real_db, setari_cleanup):
    """Fix A (cross-tenant mass-assignment): `company_id` is excluded from
    LocationRepository's update patch whitelist (LOCATION_UPDATE_FIELDS) --
    a PUT body that includes it (trying to re-point the location to
    OTHER_COMPANY_ID) must have it silently dropped, leaving the row in the
    caller's own company. Other whitelisted fields in the same patch (name)
    must still apply normally."""
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/locations', json={'name': 'Depozit IDOR', 'code': f'IDOR-{TEST_COMPANY_ID}'})
    assert r.status_code == 201
    location_id = r.get_json()['location']['id']

    r_upd = client.put(
        f'/api/logistics/locations/{location_id}',
        json={'name': 'Still Mine', 'company_id': OTHER_COMPANY_ID},
    )
    assert r_upd.status_code == 200
    updated = r_upd.get_json()['location']
    assert updated['name'] == 'Still Mine', 'the whitelisted name field must still apply'
    assert updated['company_id'] == TEST_COMPANY_ID, 'company_id in the patch body must be ignored, not applied'

    assert LocationRepository().get_location_for_company(location_id, OTHER_COMPANY_ID) is None
    still_mine = LocationRepository().get_location_for_company(location_id, TEST_COMPANY_ID)
    assert still_mine is not None
    assert still_mine['name'] == 'Still Mine'


def test_position_update_repo_ignores_company_id_and_location_id_in_patch(require_real_db, setari_cleanup):
    """Fix A (cross-tenant mass-assignment): PositionRepository's update
    patch whitelist (POSITION_UPDATE_FIELDS) excludes BOTH `company_id` and
    `location_id` -- a patch trying to set either must be silently dropped,
    leaving the position under its original company and location.

    No PUT route is wired up for positions yet (only create/delete), so
    this exercises PositionRepository.update_position() directly --
    mirrors test_care_program_repo_create_rejects_missing_company_id's
    repo-level pattern below."""
    location_repo = LocationRepository()
    position_repo = PositionRepository()

    own_location = location_repo.create_location({
        'name': 'Hala proprie', 'code': f'HALA-OWN-{TEST_COMPANY_ID}', 'company_id': TEST_COMPANY_ID,
    })
    other_location = location_repo.create_location({
        'name': 'Hala altcuiva', 'code': f'HALA-OTHER-{OTHER_COMPANY_ID}', 'company_id': OTHER_COMPANY_ID,
    })
    position = position_repo.create_position({
        'location_id': own_location['id'], 'code': 'P-IDOR', 'company_id': TEST_COMPANY_ID,
    })

    updated = position_repo.update_position(
        position['id'],
        {'code': 'P-RENAMED', 'company_id': OTHER_COMPANY_ID, 'location_id': other_location['id']},
        TEST_COMPANY_ID,
    )
    assert updated is not None
    assert updated['code'] == 'P-RENAMED', 'the whitelisted code field must still apply'
    assert updated['company_id'] == TEST_COMPANY_ID, 'company_id in the patch must be ignored'
    assert updated['location_id'] == own_location['id'], 'location_id in the patch must be ignored'


def test_location_create_duplicate_code_returns_400_not_500(app, monkeypatch, require_real_db, setari_cleanup):
    """Fix B (validation -> 400, not 500): logistics_locations.code is
    UNIQUE globally -- a second create with the same code must hit
    psycopg2.IntegrityError (UniqueViolation) and be mapped to 400, not an
    uncaught 500."""
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    code = f'DUP-{TEST_COMPANY_ID}'

    r1 = client.post('/api/logistics/locations', json={'name': 'Prima', 'code': code})
    assert r1.status_code == 201

    r2 = client.post('/api/logistics/locations', json={'name': 'A doua', 'code': code})
    assert r2.status_code == 400
    assert 'error' in r2.get_json()

    # Only the first row exists -- the failed insert must not have left a
    # partial/duplicate row behind (BaseRepository.execute() rolls back).
    locations = LocationRepository().list_locations(company_id=TEST_COMPANY_ID, active_only=False)
    assert len([loc for loc in locations if loc['code'] == code]) == 1


def test_location_create_over_length_code_returns_400_not_500(app, monkeypatch, require_real_db, setari_cleanup):
    """Fix B (validation -> 400, not 500): logistics_locations.code is
    VARCHAR(20) -- a code longer than that must hit psycopg2.DataError
    (StringDataRightTruncation) and be mapped to 400, not an uncaught 500."""
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/locations', json={'name': 'Prea lung', 'code': 'X' * 50})
    assert r.status_code == 400
    assert 'error' in r.get_json()


def test_positions_create_delete_are_company_scoped(app, monkeypatch, require_real_db, setari_cleanup):
    # Monkeypatching `current_user` replaces shared module state, not a
    # per-client identity -- every "own company" action happens before the
    # OTHER_COMPANY_ID client is ever created, and `client` is
    # re-established (re-patched back) before the final own-company
    # delete below.
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r_loc = client.post('/api/logistics/locations', json={'name': 'Hala', 'code': f'HAL-{TEST_COMPANY_ID}'})
    location_id = r_loc.get_json()['location']['id']

    r_pos = client.post(f'/api/logistics/locations/{location_id}/positions', json={'code': 'P-01'})
    assert r_pos.status_code == 201
    position = r_pos.get_json()['position']
    assert position['company_id'] == TEST_COMPANY_ID
    position_id = position['id']

    other_client = _client_as(app, monkeypatch, OTHER_COMPANY_ID)
    r_cross_create = other_client.post(f'/api/logistics/locations/{location_id}/positions', json={'code': 'HIJACK'})
    assert r_cross_create.status_code == 404
    r_cross_del = other_client.delete(f'/api/logistics/locations/{location_id}/positions', json={'position_id': position_id})
    assert r_cross_del.status_code == 404
    assert PositionRepository().get_position_for_company(position_id, TEST_COMPANY_ID) is not None

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r_del = client.delete(f'/api/logistics/locations/{location_id}/positions', json={'position_id': position_id})
    assert r_del.status_code == 200
    assert PositionRepository().get_position_for_company(position_id, TEST_COMPANY_ID) is None


# ── Checklisturi ─────────────────────────────────────────────────────

def test_checklists_get_seeds_defaults_when_empty_and_is_idempotent(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)

    r = client.get('/api/logistics/checklists')
    assert r.status_code == 200
    checklists = r.get_json()['checklists']
    by_destinatie = {c['destinatie']: c for c in checklists}
    assert set(by_destinatie) == {'Intern', 'AAP', 'Export', 'Expunere'}
    assert [i['label'] for i in by_destinatie['Intern']['items']] == ['Inspecție PDI', 'Documente de livrare']
    assert [i['label'] for i in by_destinatie['AAP']['items']] == [
        'Recondiționare AAP', 'Programare RAR', 'Dosar comercial',
    ]
    assert [i['label'] for i in by_destinatie['Export']['items']] == ['Documente de export', 'Inspecție tehnică']
    assert [i['label'] for i in by_destinatie['Expunere']['items']] == [
        'Pregătire pentru expunere', 'Inspecție PDI',
    ]
    for c in checklists:
        assert c['company_id'] == TEST_COMPANY_ID

    r2 = client.get('/api/logistics/checklists')
    assert len(r2.get_json()['checklists']) == 4, 'a second GET must not create duplicate seed rows'


def test_checklist_put_is_idempotent_upsert_and_company_scoped(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    new_items = [{'label': 'Pas unic', 'done': False}]

    r1 = client.put('/api/logistics/checklists/Intern', json={'items': new_items})
    assert r1.status_code == 200
    assert r1.get_json()['checklist']['items'] == new_items

    r2 = client.put('/api/logistics/checklists/Intern', json={'items': new_items})
    assert r2.status_code == 200

    rows = ChecklistRepository().list_by_company(TEST_COMPANY_ID)
    intern_rows = [row for row in rows if row['destinatie'] == 'Intern']
    assert len(intern_rows) == 1, 'PUT must upsert, never duplicate'

    # Another company's checklist for the same destinatie is untouched.
    other_client = _client_as(app, monkeypatch, OTHER_COMPANY_ID)
    other_client.put('/api/logistics/checklists/Intern', json={'items': [{'label': 'Altceva', 'done': False}]})
    mine = ChecklistRepository().get(TEST_COMPANY_ID, 'Intern')
    theirs = ChecklistRepository().get(OTHER_COMPANY_ID, 'Intern')
    assert mine['items'] == new_items
    assert theirs['items'] == [{'label': 'Altceva', 'done': False}]


def test_checklist_put_rejects_unknown_destinatie(app, monkeypatch, require_real_db):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.put('/api/logistics/checklists/NotARealDestinatie', json={'items': []})
    assert r.status_code == 400


# ── Îngrijire (care programs) ────────────────────────────────────────

def test_care_programs_get_seeds_defaults_when_empty_and_is_idempotent(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)

    r = client.get('/api/logistics/care-programs')
    assert r.status_code == 200
    programs = r.get_json()['care_programs']
    by_name = {p['name']: p for p in programs}
    assert set(by_name) == {'Verificare baterie 12 V', 'Verificare încărcare tracțiune'}
    assert by_name['Verificare baterie 12 V']['interval_days'] == 14
    assert by_name['Verificare baterie 12 V']['unit'] == 'V'
    assert by_name['Verificare încărcare tracțiune']['interval_days'] == 7
    assert by_name['Verificare încărcare tracțiune']['unit'] == '%'
    for p in programs:
        assert p['approval_state'] == 'Așteaptă aprobare'
        assert p['company_id'] == TEST_COMPANY_ID

    r2 = client.get('/api/logistics/care-programs')
    assert len(r2.get_json()['care_programs']) == 2, 'a second GET must not create duplicate seed rows'


def test_care_program_create_over_length_name_returns_400_not_500(app, monkeypatch, require_real_db, setari_cleanup):
    """Fix B (validation -> 400, not 500): logistics_care_programs.name is
    VARCHAR(120) -- a value longer than that must hit psycopg2.DataError
    and be mapped to 400, not an uncaught 500."""
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/care-programs', json={'name': 'X' * 200})
    assert r.status_code == 400
    assert 'error' in r.get_json()


def test_care_programs_create_update_delete_are_company_scoped(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)

    r = client.post('/api/logistics/care-programs', json={'name': 'Spălare', 'interval_days': 30, 'unit': 'zile'})
    assert r.status_code == 201
    program = r.get_json()['care_program']
    assert program['company_id'] == TEST_COMPANY_ID
    program_id = program['id']

    r_upd = client.put(f'/api/logistics/care-programs/{program_id}', json={'approval_state': 'Activ'})
    assert r_upd.status_code == 200
    assert r_upd.get_json()['care_program']['approval_state'] == 'Activ'

    # Monkeypatching `current_user` replaces shared module state, not a
    # per-client identity -- `client` must be re-established (re-patched
    # back to TEST_COMPANY_ID) after the cross-tenant checks below.
    other_client = _client_as(app, monkeypatch, OTHER_COMPANY_ID)
    r_cross_upd = other_client.put(f'/api/logistics/care-programs/{program_id}', json={'approval_state': 'Simulare'})
    assert r_cross_upd.status_code == 404
    r_cross_del = other_client.delete(f'/api/logistics/care-programs/{program_id}')
    assert r_cross_del.status_code == 404

    still_there = CareProgramRepository().get(program_id, TEST_COMPANY_ID)
    assert still_there is not None
    assert still_there['approval_state'] == 'Activ'

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r_del = client.delete(f'/api/logistics/care-programs/{program_id}')
    assert r_del.status_code == 200
    assert CareProgramRepository().get(program_id, TEST_COMPANY_ID) is None


def test_care_program_repo_create_rejects_missing_company_id(require_real_db):
    """Carry-forward fix (Task 2 review): CareProgramRepository.create()
    must reject a create with no company_id instead of silently inserting
    a NULL-company orphan row."""
    with pytest.raises(ValueError):
        CareProgramRepository().create({'name': 'Orphan'})


# ── Sincronizare ─────────────────────────────────────────────────────

def test_intake_events_route_lists_recent_and_is_company_scoped(app, monkeypatch, require_real_db, setari_cleanup):
    IntakeEventRepository().log(
        'AW-EVT-MINE', 'Transport in derulare', {'x': 1}, 1700000000, 'created', company_id=TEST_COMPANY_ID,
    )
    IntakeEventRepository().log(
        'AW-EVT-THEIRS', 'Transport in derulare', {'x': 2}, 1700000100, 'created', company_id=OTHER_COMPANY_ID,
    )

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.get('/api/logistics/intake/events')
    assert r.status_code == 200
    order_refs = {e['order_ref'] for e in r.get_json()['events']}
    assert 'AW-EVT-MINE' in order_refs
    assert 'AW-EVT-THEIRS' not in order_refs


def test_intake_simulate_creates_vehicle_via_real_apply_event(app, monkeypatch, require_real_db, setari_cleanup):
    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.post('/api/logistics/intake/simulate')
    assert r.status_code == 200
    body = r.get_json()
    assert body['result']['result'] == 'created'
    vehicle_id = body['result']['vehicle_id']

    vehicle = LogisticsVehicleRepository().get_vehicle_by_id(vehicle_id)
    assert vehicle is not None
    assert vehicle['company_id'] == TEST_COMPANY_ID
    assert vehicle['order_ref'] == body['event']['order_ref']

    # A real event log row was written too -- not faked / bypassing apply_event.
    logged = IntakeEventRepository().list_for_order(vehicle['order_ref'])
    assert len(logged) == 1
    assert logged[0]['result'] == 'created'


# ── Utilizatori ──────────────────────────────────────────────────────

def test_users_route_lists_company_users_scoped_without_password(app, monkeypatch, require_real_db, setari_users_cleanup):
    mine_email = f'setari-user-{uuid.uuid4().hex[:8]}@example.com'
    theirs_email = f'setari-user-{uuid.uuid4().hex[:8]}@example.com'

    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute(
            'INSERT INTO users (name, email, company_id) VALUES (%s, %s, %s)',
            ('Mine Testerescu', mine_email, TEST_COMPANY_ID),
        )
        cur.execute(
            'INSERT INTO users (name, email, company_id) VALUES (%s, %s, %s)',
            ('Theirs Testerescu', theirs_email, OTHER_COMPANY_ID),
        )
        conn.commit()
    finally:
        release_db(conn)

    client = _client_as(app, monkeypatch, TEST_COMPANY_ID)
    r = client.get('/api/logistics/users')
    assert r.status_code == 200
    users = r.get_json()['users']
    emails = {u['email'] for u in users}
    assert mine_email in emails
    assert theirs_email not in emails
    for u in users:
        assert 'password_hash' not in u
