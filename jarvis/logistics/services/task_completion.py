"""Complete a logistics task — and, when it's recurrent, roll the next
occurrence forward.

Completing a task marks it Finalizat (recording an optional measurement, e.g.
an Îngrijire reading). If the task carries a `recurrence_days` cadence, a fresh
copy is scheduled `recurrence_days` out from its due date (or from today when it
had none), so periodic care perpetuates itself. The completed row stays as the
Finalizat log for that cycle (visible in Istoric).

Own-company only: the caller's `company_id` must match the task's, else the
function returns None (fail closed) — the route turns that into a 403/404.
"""
from datetime import date, datetime, timedelta
from typing import Any, Dict, Optional

from logistics.repositories.task_repository import TaskRepository


def _base_datetime(due_at: Any) -> datetime:
    """The datetime a recurrence rolls from: the task's due_at, or today."""
    if due_at:
        try:
            return datetime.fromisoformat(str(due_at))
        except ValueError:
            pass
    return datetime.combine(date.today(), datetime.min.time())


def complete_task(task_id: int, company_id: int,
                  measured_result: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Mark a task done; roll the next occurrence if recurrent.

    Returns `{'completed': <task>, 'next': <task|None>}`, or None when the task
    isn't found for `company_id` (own-company guard).
    """
    repo = TaskRepository()
    task = repo.get_task_by_id(task_id)
    if task is None or task.get('company_id') != company_id:
        return None

    patch: Dict[str, Any] = {'status': 'Finalizat'}
    if measured_result is not None:
        patch['measured_result'] = measured_result
    completed = repo.update_task(task_id, patch)

    next_task = None
    recurrence_days = task.get('recurrence_days')
    if recurrence_days:
        next_due = _base_datetime(task.get('due_at')) + timedelta(days=int(recurrence_days))
        next_task = repo.create_task({
            'vehicle_id': task['vehicle_id'],
            'action': task.get('action'),
            'type': task.get('type'),
            'assignee': task.get('assignee'),
            'recurrence_days': recurrence_days,
            'status': 'De făcut',
            'due_at': next_due.strftime('%Y-%m-%dT%H:%M'),
            'company_id': company_id,
        })

    return {'completed': completed, 'next': next_task}
