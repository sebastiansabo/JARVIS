"""Kanban board routes — the browser-facing Panou de lucru API: the
read-only board (Task 7), the move action (Task 8's `POST .../move`), and a
minimal task-create endpoint (Task 6 of the workspace plan — backs the
Calendar tab's "Programare nouă" dialog).

Same surface as routes/vehicles.py (NOT jarvis-alpha's server-to-server
intake feed in routes/intake.py) — gated by `@login_required`, with the
acting company resolved from `current_user` via the shared
`_user_company_id()` helper (imported from vehicles.py — see that module's
docstring for the Phase-1 scope this rides on).

No SQL here (per repo convention) — every query/write goes through
`TaskRepository`/`LogisticsVehicleRepository`/`logistics.services.moves.move_task`.
Exception mapping mirrors routes/vehicles.py's documented convention,
extended with the move-specific cases and the two DB-constraint cases a
malformed create body can hit:
  MoveError                -> 400 {error: <code>}  (a gate rejected the move)
  ValueError                -> 400
  psycopg2.IntegrityError   -> 400  (duplicate/FK, etc.)
  psycopg2.DataError        -> 400  (over-length/malformed value)
  PermissionError           -> 403  (task/vehicle belongs to another company)
  anything else             -> 500 (logged)
"""
import logging

import psycopg2
from flask import request, jsonify
from flask_login import login_required, current_user

from logistics import logistics_bp
from logistics.repositories.history_repository import HistoryRepository
from logistics.repositories.task_repository import BOARD_STATUSES, TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services import notifications
from logistics.services.moves import MoveError, move_task
from logistics.services.task_completion import complete_task
from .vehicles import _company_filters, _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_task_repo = TaskRepository()
_vehicle_repo = LogisticsVehicleRepository()
_history_repo = HistoryRepository()

# Query-string keys forwarded straight through to get_board()'s filters
# dict when present and non-empty. location_id is handled separately (needs
# int coercion); company_id is never taken from the client -- it always
# comes from current_user below (see _user_company_id).
_PASSTHROUGH_FILTER_KEYS = ('q', 'assignee')

# Required body fields for the minimal create-task endpoint below.
_CREATE_TASK_REQUIRED_FIELDS = ('vehicle_id', 'action', 'type')


@logistics_bp.route('/api/logistics/board', methods=['GET'])
@login_required
@logistics_required
def get_board():
    """Kanban board — tasks grouped into the four fixed-order status
    columns (`De făcut` / `În lucru` / `Blocat` / `Finalizat`).

    Query params: q, location_id, assignee. company_id is never a query
    param here — it's always the caller's own company (see
    _user_company_id), so a request can't read another tenant's board by
    passing a different id.
    """
    filters = dict(_company_filters())

    for key in _PASSTHROUGH_FILTER_KEYS:
        value = request.args.get(key)
        if value:
            filters[key] = value

    location_id_raw = request.args.get('location_id')
    if location_id_raw:
        try:
            filters['location_id'] = int(location_id_raw)
        except (TypeError, ValueError):
            return jsonify({'error': 'location_id must be an integer'}), 400

    try:
        board = _task_repo.get_board(filters)
        return jsonify({'board': board}), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error(
            'Kanban board query failed (company_id=%r, filters=%r): %s',
            filters.get('company_id'), filters, e, exc_info=True,
        )
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/tasks/<int:task_id>/move', methods=['POST'])
@login_required
@logistics_required
def move_task_route(task_id):
    """Move a Kanban card to a new status. Body: `{to_status, block?,
    reception?, measured?}` where `block` (required only when
    `to_status == 'Blocat'`) is `{responsible, next_action}`, `reception`
    (required only when moving a `Recepție` task to `Finalizat` —
    "Confirmă recepția") is `{vin, location_id, position_id, keys,
    condition, cmr_document_id, checklist, has_damage}` (Flux 01: a signed
    CMR document id, the completed inspection checklist, and the damage
    toggle — see services/reception.py), and `measured` (required only when
    moving an `Îngrijire` task to `Finalizat`) is `{value, unit}`.

    Cross-tenant write guard: the task's own company (via its vehicle) must
    match the caller's company (see `_user_company_id`) — a task from
    another tenant 403s rather than 404ing or silently succeeding, so a
    probing client can't distinguish "not yours" from "doesn't exist".
    """
    body = request.get_json(silent=True) or {}
    to_status = body.get('to_status')
    if not isinstance(to_status, str) or not to_status:
        return jsonify({'error': 'to_status is required'}), 400
    # The status column has no DB-level CHECK constraint, and get_board()
    # silently drops any row whose status isn't one of the four columns --
    # reject an unrecognized target here instead of letting a typo'd/
    # malicious value make the card vanish from the board.
    if to_status not in BOARD_STATUSES:
        return jsonify({'error': f'to_status must be one of {BOARD_STATUSES}'}), 400

    task = _task_repo.get_task_by_id(task_id)
    if task is None:
        return jsonify({'error': f'task {task_id} not found'}), 400
    caller_company_id = _user_company_id()
    # Cross-tenant WRITE guard stays strictly own-company (the cross-company
    # tenant switcher is read-only — see vehicles.py). Fail closed: a caller
    # with no company (company_id is None) must never match a task whose own
    # company_id happens to also be None (`None == None` is True in Python,
    # unlike the `company_id = %s` SQL filter the read routes use, where a
    # NULL param matches no row) — require a real, equal company_id on both
    # sides.
    if caller_company_id is None or task.get('company_id') != caller_company_id:
        return jsonify({'error': 'Forbidden'}), 403

    ctx = {
        'block': body.get('block'),
        'reception': body.get('reception'),
        'measured': body.get('measured'),
        'actor': getattr(current_user, 'name', None) or getattr(current_user, 'email', None),
        'actor_user_id': getattr(current_user, 'id', None),
    }

    try:
        updated = move_task(task_id, to_status, ctx)
        return jsonify({'task': updated}), 200
    except MoveError as e:
        return jsonify({'error': e.code}), 400
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except PermissionError as e:
        return jsonify({'error': str(e)}), 403
    except Exception as e:
        logger.error(
            'Task move failed (task_id=%r, to_status=%r): %s',
            task_id, to_status, e, exc_info=True,
        )
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/tasks/<int:task_id>/missing', methods=['POST'])
@login_required
@logistics_required
def task_missing_route(task_id):
    """R3 — an expected car did not arrive at unload. Blocks its Recepție task
    with Dispo as responsible + a next action, records a `reception_missing`
    history row, and notifies the Dispo group to chase Curtici/transporter.
    Dispo's answer + new ETA update the task's due_at via the existing ETA
    path (the task stays the vehicle's open Recepție card while Blocat).

    Own-company write guard, same as the move route."""
    body = request.get_json(silent=True) or {}
    task = _task_repo.get_task_by_id(task_id)
    if task is None:
        return jsonify({'error': f'task {task_id} not found'}), 400
    caller_company_id = _user_company_id()
    if caller_company_id is None or task.get('company_id') != caller_company_id:
        return jsonify({'error': 'Forbidden'}), 403

    note = (body.get('note') or '').strip()
    next_action = note or 'Dispo verifică la Curtici/transportator și comunică noul ETA'
    actor = getattr(current_user, 'name', None) or getattr(current_user, 'email', None)

    try:
        updated = move_task(task_id, 'Blocat', {
            'block': {'responsible': 'Dispo', 'next_action': next_action},
            'actor': actor,
            'actor_user_id': getattr(current_user, 'id', None),
        })
        _history_repo.record_history(
            task['vehicle_id'], 'reception_missing', None,
            {'note': note or None, 'responsible': 'Dispo'},
            actor=actor, company_id=caller_company_id,
        )
        notifications.notify_group(
            caller_company_id, 'Dispo',
            title='Mașină lipsă la descărcare',
            message='O mașină așteptată nu a sosit pe trailer — poziția trebuie verificată la Curtici.',
        )
        return jsonify({'task': updated}), 200
    except MoveError as e:
        return jsonify({'error': e.code}), 400
    except Exception as e:
        logger.error('Task missing failed (task_id=%r): %s', task_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/tasks', methods=['POST'])
@login_required
@logistics_required
def create_task_route():
    """Create a new task (Kanban card) — the minimal create path backing
    the Calendar tab's "Programare nouă" dialog (Task 6 of the workspace
    plan). Body: `{vehicle_id, action, type, assignee?, due_at?}`.

    Cross-tenant write guard: the target vehicle must belong to the
    caller's own company (see _user_company_id) — mirrors
    move_task_route's guard, so a vehicle_id from another tenant 403s
    rather than silently creating a task under someone else's vehicle (or
    404ing, which would let a probing client distinguish "not yours" from
    "doesn't exist").
    """
    body = request.get_json(silent=True) or {}

    missing = [f for f in _CREATE_TASK_REQUIRED_FIELDS if not body.get(f)]
    if missing:
        return jsonify({'error': f"missing required field(s): {', '.join(missing)}"}), 400

    vehicle_id = body.get('vehicle_id')
    if not isinstance(vehicle_id, int):
        return jsonify({'error': 'vehicle_id must be an integer'}), 400

    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        return jsonify({'error': f'vehicle {vehicle_id} not found'}), 400

    caller_company_id = _user_company_id()
    # Cross-tenant WRITE guard stays strictly own-company (the tenant
    # switcher is read-only). Fail closed -- same None-vs-None guard as
    # move_task_route above.
    if caller_company_id is None or vehicle.get('company_id') != caller_company_id:
        return jsonify({'error': 'Forbidden'}), 403

    data = {
        'vehicle_id': vehicle_id,
        'action': body.get('action'),
        'type': body.get('type'),
        'assignee': body.get('assignee'),
        'due_at': body.get('due_at'),
        'company_id': caller_company_id,
    }
    # Îngrijire-write path (Fișa "Adaugă îngrijire"): forward status + measured
    # result only when provided, so an omitted status keeps the schema default
    # ('De făcut') instead of being overwritten with NULL. 'Efectuat acum' sends
    # status='Finalizat' + measured_result; 'Programează' sends due_at only.
    for optional in ('status', 'measured_result', 'recurrence_days'):
        if body.get(optional) is not None:
            data[optional] = body[optional]

    try:
        task = _task_repo.create_task(data)
        return jsonify({'task': task}), 201
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except psycopg2.IntegrityError:
        return jsonify({'error': 'Date duplicate'}), 400
    except psycopg2.DataError:
        return jsonify({'error': 'Date invalide'}), 400
    except Exception as e:
        logger.error(
            'Task create failed (vehicle_id=%r, company_id=%r): %s',
            vehicle_id, caller_company_id, e, exc_info=True,
        )
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/tasks/<int:task_id>/complete', methods=['POST'])
@login_required
@logistics_required
def complete_task_route(task_id):
    """Mark a task done (Fișă → Activități "Efectuat"). For a recurrent task
    this also schedules the next occurrence. Body: optional `{measured_result}`.

    Own-company WRITE guard (same None-vs-None rule as create_task_route): a
    task from another tenant 403s; a missing task 404s.
    """
    task = _task_repo.get_task_by_id(task_id)
    if task is None:
        return jsonify({'error': f'task {task_id} not found'}), 404
    caller_company_id = _user_company_id()
    if caller_company_id is None or task.get('company_id') != caller_company_id:
        return jsonify({'error': 'Forbidden'}), 403

    body = request.get_json(silent=True) or {}
    try:
        result = complete_task(task_id, caller_company_id, measured_result=body.get('measured_result'))
        return jsonify(result), 200
    except Exception as e:
        logger.error('Task complete failed (task_id=%r): %s', task_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
