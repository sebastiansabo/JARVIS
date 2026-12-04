"""Parc register next_task + doc_alert columns (list_vehicles subqueries).

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_register_columns.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from datetime import date, timedelta  # noqa: E402

from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.document_repository import LogisticsDocumentRepository  # noqa: E402
from logistics.repositories.checklist_repository import ChecklistRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402


def _row_for(order_ref):
    rows = LogisticsVehicleRepository().list_vehicles({'company_id': TEST_COMPANY_ID})
    return next(r for r in rows if r['comanda'] == order_ref)


def test_next_task_and_doc_alert_expired(require_real_db, logistics_cleanup):
    v = LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-REG-1', 'model': 'Audi A4', 'company_id': TEST_COMPANY_ID})
    due = f'{(date.today() + timedelta(days=3)).isoformat()}T09:00'
    TaskRepository().create_task({
        'vehicle_id': v['id'], 'action': 'RAR', 'type': 'Programare',
        'status': 'De făcut', 'due_at': due, 'company_id': TEST_COMPANY_ID})
    LogisticsDocumentRepository().create({
        'vehicle_id': v['id'], 'company_id': TEST_COMPANY_ID, 'document_type': 'itp',
        'file_url': 'https://x', 'expires_on': (date.today() - timedelta(days=1)).isoformat()})

    row = _row_for('AW-REG-1')
    assert row['next_task']['action'] == 'RAR'
    assert row['doc_alert'] == 'expired'
    # names the urgent document so the register can say which one expired
    assert row['doc_alert_label'] == 'itp'


def test_doc_alert_expiring_and_none(require_real_db, logistics_cleanup):
    vrepo = LogisticsVehicleRepository()
    v2 = vrepo.create_vehicle({'order_ref': 'AW-REG-2', 'model': 'A6', 'company_id': TEST_COMPANY_ID})
    LogisticsDocumentRepository().create({
        'vehicle_id': v2['id'], 'company_id': TEST_COMPANY_ID, 'document_type': 'rca',
        'file_url': 'https://x', 'expires_on': (date.today() + timedelta(days=10)).isoformat()})
    vrepo.create_vehicle({'order_ref': 'AW-REG-3', 'model': 'Q5', 'company_id': TEST_COMPANY_ID})  # no docs/tasks

    assert _row_for('AW-REG-2')['doc_alert'] == 'expiring'
    assert _row_for('AW-REG-2')['doc_alert_label'] == 'rca'
    assert _row_for('AW-REG-3')['doc_alert'] == 'none'
    assert _row_for('AW-REG-3')['doc_alert_label'] is None
    assert _row_for('AW-REG-3')['next_task'] is None


def test_register_checklist_remaining(require_real_db, logistics_cleanup):
    ChecklistRepository().upsert_for_destinatie(
        TEST_COMPANY_ID, 'Intern', [{'label': 'A', 'done': False}, {'label': 'B', 'done': False}])
    vrepo = LogisticsVehicleRepository()
    v = vrepo.create_vehicle({'order_ref': 'AW-CLR-1', 'model': 'A4',
                              'company_id': TEST_COMPANY_ID, 'destinatie': 'Intern'})
    vrepo.set_checklist_item(v['id'], TEST_COMPANY_ID, 'A', True)
    assert _row_for('AW-CLR-1')['checklist_remaining'] == 1

    # no destinație (no template) → nothing outstanding
    vrepo.create_vehicle({'order_ref': 'AW-CLR-2', 'model': 'A4', 'company_id': TEST_COMPANY_ID})
    assert _row_for('AW-CLR-2')['checklist_remaining'] == 0
