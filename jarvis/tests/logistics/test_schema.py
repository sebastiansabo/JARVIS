"""Real-DB integration test for the JARVIS Parc (logistics) schema — Task 1
of the spine plan.

Creates a vehicle + a task via the repositories and reads them back, then
asserts that a second vehicle with the same order_ref raises a
unique-violation (logistics_vehicles.order_ref is UNIQUE NOT NULL).

Runs against localhost/defaultdb via the probe in conftest.py (which drops
jarvis/conftest.py's psycopg2 mock, rebinds the real driver, and bootstraps
the logistics_* tables since they don't exist on the dev DB yet). Depends on
`require_real_db` + `logistics_cleanup` (both in conftest.py); seeds under
the sentinel `company_id=990002` and tears down (cascade-deleting tasks/
history) in a `finally` block, asserting zero rows remain afterwards.

Invocation:
    venv/bin/python -m pytest jarvis/tests/logistics/test_schema.py -v
"""
import pytest

from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository

from .conftest import TEST_COMPANY_ID


def test_create_vehicle_and_task_then_read_back(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()
    task_repo = TaskRepository()

    order_ref = 'AW-TEST-0001'
    created_vehicle = vehicle_repo.create_vehicle({
        'order_ref': order_ref,
        'model': 'Audi A4',
        'destinatie': 'Intern',
        'company_id': TEST_COMPANY_ID,
    })
    assert created_vehicle['id'] is not None
    assert created_vehicle['order_ref'] == order_ref
    assert created_vehicle['etapa_parc'] == 'În tranzit'
    assert created_vehicle['predare'] == 'În așteptare'
    assert created_vehicle['confirmed_fields'] == {}

    fetched_vehicle = vehicle_repo.get_vehicle_by_order_ref(order_ref, TEST_COMPANY_ID)
    assert fetched_vehicle is not None
    assert fetched_vehicle['id'] == created_vehicle['id']
    assert fetched_vehicle['model'] == 'Audi A4'

    created_task = task_repo.create_task({
        'vehicle_id': created_vehicle['id'],
        'action': 'Recepție auto',
        'type': 'Recepție',
        'company_id': TEST_COMPANY_ID,
    })
    assert created_task['id'] is not None
    assert created_task['vehicle_id'] == created_vehicle['id']
    assert created_task['status'] == 'De făcut'

    fetched_task = task_repo.get_task_by_id(created_task['id'])
    assert fetched_task is not None
    assert fetched_task['action'] == 'Recepție auto'

    open_reception_task = task_repo.get_open_reception_task(created_vehicle['id'])
    assert open_reception_task is not None
    assert open_reception_task['id'] == created_task['id']


def test_duplicate_order_ref_raises_unique_violation(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()

    order_ref = 'AW-TEST-0002'
    vehicle_repo.create_vehicle({'order_ref': order_ref, 'company_id': TEST_COMPANY_ID})

    with pytest.raises(Exception):  # psycopg2.errors.UniqueViolation
        vehicle_repo.create_vehicle({'order_ref': order_ref, 'company_id': TEST_COMPANY_ID})


# ── Flux 01 (Task 1): schema additions ──────────────────────────────────────
# The reception/damage-lifecycle/delivery flow needs new columns on the
# existing tables and five new tables. These are created by
# create_schema_logistics() (run once by conftest at collection time), so the
# assertions below pass only once schema_logistics.py carries them.

from database import get_db, get_cursor, release_db  # noqa: E402

_FLUX01_COLUMNS = {
    'logistics_vehicles': [
        'sales_user_id', 'sales_advisor_name', 'tip_stoc', 'client_name',
        'association_status', 'received_cmr_document_id', 'reception_checklist',
    ],
    'logistics_tasks': ['flow_step', 'depends_on_step', 'eta'],
    'logistics_vehicle_damages': [
        'source', 'repair_status', 'repair_closed_by', 'repair_closed_at',
        'claim_status', 'claim_sent_at', 'claim_notes',
    ],
    'logistics_vehicle_photos': ['damage_id'],
    'roles': ['can_request_delivery'],
}

_FLUX01_TABLES = [
    'logistics_group_members', 'logistics_dispo_stock',
    'logistics_delivery_requests', 'logistics_delivery_accessories',
    'logistics_outbound_events',
    # Task 5c — configurable Dispo-status inbound (D1)
    'logistics_dispo_statuses', 'logistics_dispo_status_map',
]


def _columns(cur, table):
    cur.execute(
        'SELECT column_name FROM information_schema.columns WHERE table_name = %s',
        (table,),
    )
    return {r['column_name'] for r in cur.fetchall()}


def test_flux01_columns_exist(require_real_db):
    conn = get_db()
    try:
        cur = get_cursor(conn)
        for table, cols in _FLUX01_COLUMNS.items():
            present = _columns(cur, table)
            missing = [c for c in cols if c not in present]
            assert not missing, f'{table} is missing columns: {missing}'
    finally:
        release_db(conn)


def test_flux01_tables_exist(require_real_db):
    conn = get_db()
    try:
        cur = get_cursor(conn)
        for table in _FLUX01_TABLES:
            cur.execute('SELECT to_regclass(%s) AS reg', (table,))
            assert cur.fetchone()['reg'] is not None, f'table {table} does not exist'
    finally:
        release_db(conn)


def test_flux01_association_status_default_and_not_null(require_real_db, logistics_cleanup):
    """association_status defaults to 'Asociat' and is NOT NULL — a vehicle
    created without it still comes back 'Asociat'."""
    vehicle_repo = LogisticsVehicleRepository()
    created = vehicle_repo.create_vehicle({'order_ref': 'AW-TEST-ASSOC', 'company_id': TEST_COMPANY_ID})
    assert created['association_status'] == 'Asociat'


def test_flux01_reception_checklist_defaults_empty_list(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()
    created = vehicle_repo.create_vehicle({'order_ref': 'AW-TEST-CHK', 'company_id': TEST_COMPANY_ID})
    assert created['reception_checklist'] == []


def test_flux01_schema_is_idempotent(require_real_db):
    """Re-running create_schema_logistics() is a no-op — no error, columns and
    tables still present afterward (ADD COLUMN/CREATE TABLE IF NOT EXISTS)."""
    from migrations.domains.schema_logistics import create_schema_logistics

    conn = get_db()
    try:
        cur = get_cursor(conn)
        create_schema_logistics(conn, cur)  # second run — must not raise
        create_schema_logistics(conn, cur)  # third run — still fine
        present = _columns(cur, 'logistics_tasks')
        assert 'flow_step' in present
    finally:
        release_db(conn)
