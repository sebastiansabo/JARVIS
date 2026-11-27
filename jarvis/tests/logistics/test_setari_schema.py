"""Real-DB integration tests for the JARVIS Parc Setări schema (Task 2 of
the spine plan) — logistics_checklists and logistics_care_programs.

Runs against localhost/defaultdb via the probe in conftest.py (which drops
jarvis/conftest.py's psycopg2 mock, rebinds the real driver, and bootstraps
every logistics_* table, including the two added here, since
create_schema_logistics() is idempotent and re-run on every probe).

Neither table cascades off logistics_vehicles, so this file owns its own
cleanup (deleting sentinel-company rows in a try/finally, mirroring the
`logistics_cleanup` fixture's before/after/assert-zero idiom) instead of
relying on conftest.py's vehicle-scoped fixture.

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest \
        jarvis/tests/logistics/test_setari_schema.py -v
"""
import pytest

from logistics.repositories.care_program_repository import CareProgramRepository
from logistics.repositories.checklist_repository import ChecklistRepository

from .conftest import TEST_COMPANY_ID, get_db, get_cursor, release_db

OTHER_COMPANY_ID = 990003  # a second tenant, used only to prove company-scoping


@pytest.fixture
def setari_cleanup():
    """Delete sentinel-company rows (both TEST_COMPANY_ID and
    OTHER_COMPANY_ID) from logistics_checklists/logistics_care_programs
    before and after the test; asserts zero rows remain afterwards."""

    def _delete():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute(
                'DELETE FROM logistics_checklists WHERE company_id IN (%s, %s)',
                (TEST_COMPANY_ID, OTHER_COMPANY_ID),
            )
            cur.execute(
                'DELETE FROM logistics_care_programs WHERE company_id IN (%s, %s)',
                (TEST_COMPANY_ID, OTHER_COMPANY_ID),
            )
            conn.commit()
        finally:
            release_db(conn)

    _delete()
    yield
    _delete()

    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute(
            'SELECT COUNT(*) AS cnt FROM logistics_checklists WHERE company_id IN (%s, %s)',
            (TEST_COMPANY_ID, OTHER_COMPANY_ID),
        )
        remaining_checklists = cur.fetchone()['cnt']
        cur.execute(
            'SELECT COUNT(*) AS cnt FROM logistics_care_programs WHERE company_id IN (%s, %s)',
            (TEST_COMPANY_ID, OTHER_COMPANY_ID),
        )
        remaining_programs = cur.fetchone()['cnt']
    finally:
        release_db(conn)
    assert remaining_checklists == 0, f'teardown left {remaining_checklists} orphan logistics_checklists row(s)'
    assert remaining_programs == 0, f'teardown left {remaining_programs} orphan logistics_care_programs row(s)'


# ── Checklists ──

def test_upsert_for_destinatie_then_read_back(require_real_db, setari_cleanup):
    repo = ChecklistRepository()

    items = [{'label': 'Verifică anvelope', 'done': False}, {'label': 'Verifică nivel ulei', 'done': False}]
    created = repo.upsert_for_destinatie(TEST_COMPANY_ID, 'Intern', items)
    assert created['company_id'] == TEST_COMPANY_ID
    assert created['destinatie'] == 'Intern'
    assert created['items'] == items

    fetched = repo.get(TEST_COMPANY_ID, 'Intern')
    assert fetched is not None
    assert fetched['items'] == items

    all_for_company = repo.list_by_company(TEST_COMPANY_ID)
    assert len(all_for_company) == 1
    assert all_for_company[0]['destinatie'] == 'Intern'


def test_reupsert_updates_not_duplicates(require_real_db, setari_cleanup):
    repo = ChecklistRepository()

    repo.upsert_for_destinatie(TEST_COMPANY_ID, 'Export', [{'label': 'Pas 1', 'done': False}])
    updated_items = [{'label': 'Pas 1', 'done': True}, {'label': 'Pas 2', 'done': False}]
    updated = repo.upsert_for_destinatie(TEST_COMPANY_ID, 'Export', updated_items)
    assert updated['items'] == updated_items

    rows = repo.list_by_company(TEST_COMPANY_ID)
    export_rows = [r for r in rows if r['destinatie'] == 'Export']
    assert len(export_rows) == 1, 're-upsert must update the existing row, not insert a duplicate'
    assert export_rows[0]['items'] == updated_items


def test_checklists_scoped_per_company(require_real_db, setari_cleanup):
    repo = ChecklistRepository()

    repo.upsert_for_destinatie(TEST_COMPANY_ID, 'AAP', [{'label': 'A', 'done': False}])
    repo.upsert_for_destinatie(OTHER_COMPANY_ID, 'AAP', [{'label': 'B', 'done': False}])

    mine = repo.get(TEST_COMPANY_ID, 'AAP')
    theirs = repo.get(OTHER_COMPANY_ID, 'AAP')
    assert mine['items'] == [{'label': 'A', 'done': False}]
    assert theirs['items'] == [{'label': 'B', 'done': False}]


# ── Care programs ──

def test_create_list_update_delete_care_program(require_real_db, setari_cleanup):
    repo = CareProgramRepository()

    created = repo.create({
        'company_id': TEST_COMPANY_ID,
        'name': 'Spălare exterior',
        'interval_days': 14,
        'unit': 'zile',
    })
    assert created['id'] is not None
    assert created['name'] == 'Spălare exterior'
    assert created['requires_measured_result'] is True
    assert created['approval_state'] == 'Așteaptă aprobare'
    assert created['is_active'] is True

    listed = repo.list(TEST_COMPANY_ID)
    assert len(listed) == 1
    assert listed[0]['id'] == created['id']

    updated = repo.update(created['id'], {'approval_state': 'Activ', 'is_active': True}, TEST_COMPANY_ID)
    assert updated['approval_state'] == 'Activ'

    deleted_count = repo.delete(created['id'], TEST_COMPANY_ID)
    assert deleted_count == 1
    assert repo.list(TEST_COMPANY_ID) == []


def test_update_and_delete_are_company_scoped(require_real_db, setari_cleanup):
    repo = CareProgramRepository()

    created = repo.create({
        'company_id': TEST_COMPANY_ID,
        'name': 'Verificare baterie',
        'interval_days': 30,
        'unit': 'zile',
    })
    program_id = created['id']

    # A different company cannot update it...
    not_updated = repo.update(program_id, {'name': 'Hijacked'}, OTHER_COMPANY_ID)
    assert not_updated is None
    still_there = repo.list(TEST_COMPANY_ID)
    assert still_there[0]['name'] == 'Verificare baterie'

    # ...nor delete it.
    not_deleted_count = repo.delete(program_id, OTHER_COMPANY_ID)
    assert not_deleted_count == 0
    assert len(repo.list(TEST_COMPANY_ID)) == 1

    # The owning company still can.
    deleted_count = repo.delete(program_id, TEST_COMPANY_ID)
    assert deleted_count == 1
    assert repo.list(TEST_COMPANY_ID) == []
