"""logistics_tasks.recurrence_days — cadence for recurring care tasks.

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_recurrence.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402


def test_create_task_persists_recurrence_days(require_real_db, logistics_cleanup):
    v = LogisticsVehicleRepository().create_vehicle(
        {'order_ref': 'AW-R-1', 'model': 'A4', 'company_id': TEST_COMPANY_ID})
    t = TaskRepository().create_task({
        'vehicle_id': v['id'], 'action': 'Spălare', 'type': 'Îngrijire',
        'recurrence_days': 30, 'company_id': TEST_COMPANY_ID})
    assert t['recurrence_days'] == 30
    assert TaskRepository().list_tasks({'vehicle_id': v['id']})[0]['recurrence_days'] == 30


def test_recurrence_days_defaults_null_for_one_time(require_real_db, logistics_cleanup):
    v = LogisticsVehicleRepository().create_vehicle(
        {'order_ref': 'AW-R-2', 'model': 'A4', 'company_id': TEST_COMPANY_ID})
    t = TaskRepository().create_task({
        'vehicle_id': v['id'], 'action': 'Recepție', 'type': 'Recepție',
        'company_id': TEST_COMPANY_ID})
    assert t['recurrence_days'] is None
