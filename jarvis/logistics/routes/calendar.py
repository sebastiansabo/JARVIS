"""Calendar route — the browser-facing Parc "Calendar" tab aggregate API
(Task 5 of the `2026-11-27-jarvis-parc-workspace` plan).

Same surface as routes/vehicles.py / routes/dashboard.py (NOT jarvis-alpha's
server-to-server intake feed in routes/intake.py) — gated by
`@login_required`, with the acting company resolved from `current_user` via
the shared `_user_company_id()` helper (imported from vehicles.py — see that
module's docstring for the Phase-1 scope this rides on).

No SQL here (per repo convention) — every query goes through
`TaskRepository.list_appointments`. Exception mapping mirrors
routes/vehicles.py's documented convention:
  ValueError      -> 400
  anything else   -> 500 (logged)
"""
import logging
from datetime import date, timedelta

from flask import request, jsonify
from flask_login import login_required

from logistics import logistics_bp
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories._scope import _NO_SCOPE
from .vehicles import _company_filters, logistics_required

logger = logging.getLogger('jarvis.logistics')

_task_repo = TaskRepository()


def _current_week_bounds(today: date = None):
    """Monday..Sunday of the week containing `today` (default: the server's
    actual current date) — the default range the Calendar falls back to
    when `from`/`to` query params are missing."""
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    return monday, sunday


@logistics_bp.route('/api/logistics/calendar', methods=['GET'])
@login_required
@logistics_required
def get_calendar():
    """Calendar appointments — tasks with a due_at day inside `[from, to]`
    for the caller's own company.

    Query params: `from`, `to` (YYYY-MM-DD, inclusive). Either one missing
    -> both default to the current week (Monday..Sunday). Present but not a
    valid YYYY-MM-DD date -> 400.

    company_id is never a query param here — it's always the caller's own
    `company_id` is the tenant scope (same contract as the register): `all`
    -> Toate Companiile, a numeric id -> that company if permitted (else
    403), absent -> the caller's own company.
    """
    from_raw = request.args.get('from')
    to_raw = request.args.get('to')

    if not from_raw or not to_raw:
        date_from, date_to = _current_week_bounds()
    else:
        try:
            date_from = date.fromisoformat(from_raw)
            date_to = date.fromisoformat(to_raw)
        except ValueError:
            return jsonify({'error': 'from/to must be YYYY-MM-DD dates'}), 400

    scope = _company_filters()
    try:
        appointments = _task_repo.list_appointments(
            scope.get('company_id'), date_from, date_to,
            company_ids=scope.get('company_ids', _NO_SCOPE),
        )
        return jsonify({'appointments': appointments}), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error(
            'Calendar query failed (scope=%r, from=%r, to=%r): %s',
            scope, date_from, date_to, e, exc_info=True,
        )
        return jsonify({'error': 'Internal error'}), 500
