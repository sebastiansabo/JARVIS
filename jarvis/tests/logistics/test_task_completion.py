"""complete_task — mark a task done, and auto-roll the next occurrence when
it's recurrent (recurrence_days set).

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_task_completion.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from datetime import date, timedelta  # noqa: E402

from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.services.task_completion import complete_task  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_OTHER = 990055


def _vehicle(ref):
    return LogisticsVehicleRepository().create_vehicle(
        {'order_ref': ref, 'model': 'A4', 'company_id': TEST_COMPANY_ID})


def _task(vehicle, **kw):
    data = {'vehicle_id': vehicle['id'], 'action': 'Spălare', 'type': 'Îngrijire',
            'company_id': TEST_COMPANY_ID, 'status': 'De făcut'}
    data.update(kw)
    return TaskRepository().create_task(data)


def test_complete_recurrent_rolls_next(require_real_db, logistics_cleanup):
    v = _vehicle('AW-TC-1')
    due = f'{date.today().isoformat()}T09:00'
    t = _task(v, recurrence_days=30, due_at=due)
    out = complete_task(t['id'], TEST_COMPANY_ID, measured_result={'value': 12.6, 'unit': 'V'})
    assert out['completed']['status'] == 'Finalizat'
    assert out['completed']['measured_result']['value'] == 12.6
    assert out['next'] is not None
    assert out['next']['due_at'][:10] == (date.today() + timedelta(days=30)).isoformat()
    assert out['next']['status'] == 'De făcut'
    assert out['next']['recurrence_days'] == 30


def test_complete_one_time_has_no_next(require_real_db, logistics_cleanup):
    t = _task(_vehicle('AW-TC-2'), recurrence_days=None)
    out = complete_task(t['id'], TEST_COMPANY_ID)
    assert out['completed']['status'] == 'Finalizat'
    assert out['next'] is None


def test_complete_recurrent_without_due_rolls_from_today(require_real_db, logistics_cleanup):
    t = _task(_vehicle('AW-TC-3'), recurrence_days=7, due_at=None)
    out = complete_task(t['id'], TEST_COMPANY_ID)
    assert out['next']['due_at'][:10] == (date.today() + timedelta(days=7)).isoformat()


def test_complete_other_company_returns_none(require_real_db, logistics_cleanup):
    t = _task(_vehicle('AW-TC-4'))
    assert complete_task(t['id'], _OTHER) is None
