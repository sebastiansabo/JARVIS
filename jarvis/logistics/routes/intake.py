"""Intake API routes — the HTTP surface jarvis-alpha calls to feed its
"Transport in derulare" / "ETA actualizat" / ... events into the pipeline
(`logistics.services.intake.apply_event`), plus a read-only endpoint for the
active mapping rules it's dispatched against.

Server-to-server surface — jarvis-alpha is not a logged-in JARVIS user, so
these routes are NOT behind @login_required. Auth is a fail-closed
shared-secret gate (see `_check_intake_auth`) instead.

No SQL here (per repo convention) — every route delegates to `apply_event`
or a Task-1 repository. Exception mapping:
  ValueError      -> 400
  PermissionError -> 403
  anything else   -> 500 (logged)

Two more routes live here (added for Task 11, Setări → Sincronizare):
`GET /api/logistics/intake/events` and `POST /api/logistics/intake/
simulate` — unlike the jarvis-alpha-facing routes above, these are
browser-facing (`@login_required`, company from `current_user`, same
pattern as routes/vehicles.py), not shared-secret.
"""
import hmac
import logging
import os
import time
import uuid

from flask import request, jsonify
from flask_login import login_required

from logistics import logistics_bp
from logistics.repositories.dispo_status_repository import DispoStatusRepository
from logistics.repositories.intake_event_repository import IntakeEventRepository
from logistics.repositories.mapping_rule_repository import MappingRuleRepository
from logistics.services.intake import apply_event
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

# Most recent rows returned by the Sincronizare panel's event log.
_SYNC_EVENTS_LIMIT = 50

# Demo event code the "Simulează eveniment Dispo" button pushes through
# the real apply_event() pipeline — the same trigger_code
# services/rules.py's handle_transport_in_derulare already knows.
_SIMULATE_EVENT_CODE = 'Transport in derulare'

_INTAKE_SECRET_ENV = 'LOGISTICS_INTAKE_SECRET'
_INTAKE_SECRET_HEADER = 'X-Intake-Secret'
# Explicit opt-in to run the intake surface with NO shared secret — dev/test
# only. Without this, an unset LOGISTICS_INTAKE_SECRET is a hard 503, so a
# misconfigured prod deploy fails closed instead of silently accepting
# unauthenticated writes.
_INTAKE_ALLOW_UNAUTH_ENV = 'LOGISTICS_INTAKE_ALLOW_UNAUTH'

# Log the "running unauthenticated via explicit bypass" warning once per
# process rather than once per request.
_unconfigured_auth_warned = False


def _check_intake_auth():
    """Fail-closed shared-secret gate for the jarvis-alpha feed.

    - LOGISTICS_INTAKE_SECRET set -> the request's X-Intake-Secret header
      must match it (constant-time `hmac.compare_digest`), else 401.
    - LOGISTICS_INTAKE_SECRET unset -> reject with 503 UNLESS
      LOGISTICS_INTAKE_ALLOW_UNAUTH == '1' (explicit dev/test bypass), in
      which case allow the request and warn once per process. A missing
      secret is a misconfiguration, not an implicit "open" — we never accept
      unauthenticated writes by default.

    Returns None when the request may proceed, or a (response, status)
    tuple to return immediately otherwise.
    """
    global _unconfigured_auth_warned
    secret = os.environ.get(_INTAKE_SECRET_ENV)
    if not secret:
        if os.environ.get(_INTAKE_ALLOW_UNAUTH_ENV) == '1':
            if not _unconfigured_auth_warned:
                logger.warning(
                    '%s is not set but %s=1 — the logistics intake surface is '
                    'accepting requests with NO shared-secret auth (dev/test '
                    'only; set %s before exposing this endpoint anywhere else)',
                    _INTAKE_SECRET_ENV, _INTAKE_ALLOW_UNAUTH_ENV, _INTAKE_SECRET_ENV,
                )
                _unconfigured_auth_warned = True
            return None
        logger.error(
            '%s is not set and %s!=1 — rejecting logistics intake request '
            '(503). Configure the shared secret to enable the endpoint.',
            _INTAKE_SECRET_ENV, _INTAKE_ALLOW_UNAUTH_ENV,
        )
        return jsonify({'error': 'Intake auth not configured'}), 503
    provided = request.headers.get(_INTAKE_SECRET_HEADER, '')
    if not hmac.compare_digest(provided, secret):
        return jsonify({'error': 'Unauthorized'}), 401
    return None


def _is_valid_event_body(body) -> bool:
    """True when `body` has exactly the shape apply_event() needs:
    order_ref (non-empty str), code (non-empty str), event_ts (int),
    payload (dict)."""
    if not isinstance(body, dict):
        return False
    if not isinstance(body.get('order_ref'), str) or not body['order_ref']:
        return False
    if not isinstance(body.get('code'), str) or not body['code']:
        return False
    # bool is an int subclass in Python — exclude it, event_ts is a Unix ts.
    if not isinstance(body.get('event_ts'), int) or isinstance(body.get('event_ts'), bool):
        return False
    if not isinstance(body.get('payload'), dict):
        return False
    return True


def _log_ignored_attempt(body) -> None:
    """Best-effort audit row for a malformed/invalid intake POST.

    logistics_intake_events.order_ref/code/event_ts are NOT NULL columns,
    so a body that's missing one of those fields can't be logged with a
    literal None in that slot — we fall back to an empty-string/0 sentinel
    instead so the row (and the raw body, in `payload`) is always captured
    for debugging, and this never raises past "the body was bad" into "the
    DB insert blew up too".
    """
    order_ref = body.get('order_ref') if isinstance(body, dict) else None
    code = body.get('code') if isinstance(body, dict) else None
    event_ts = body.get('event_ts') if isinstance(body, dict) else None

    safe_order_ref = order_ref if isinstance(order_ref, str) else ''
    safe_code = code if isinstance(code, str) else ''
    safe_event_ts = event_ts if isinstance(event_ts, int) and not isinstance(event_ts, bool) else 0

    IntakeEventRepository().log(safe_order_ref, safe_code, body, safe_event_ts, 'ignored')


@logistics_bp.route('/api/logistics/intake/events', methods=['POST'])
def intake_events():
    """Ingest one jarvis-alpha event: {order_ref, code, event_ts, payload}.

    A malformed/incomplete/non-JSON body is never a 500 — jarvis-alpha
    retries any non-2xx response, and a permanently malformed payload would
    then retry forever. Instead it's logged to logistics_intake_events
    (result='ignored') and the response is still 200 {"result": "ignored"}.
    """
    auth_err = _check_intake_auth()
    if auth_err is not None:
        return auth_err

    body = request.get_json(silent=True)

    if not _is_valid_event_body(body):
        _log_ignored_attempt(body)
        return jsonify({'result': 'ignored'}), 200

    try:
        outcome = apply_event(body)
        return jsonify(outcome), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except PermissionError as e:
        return jsonify({'error': str(e)}), 403
    except Exception as e:
        logger.error(f'Intake event processing failed (order_ref={body.get("order_ref")!r}): {e}', exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/intake/mapping', methods=['GET'])
def intake_mapping():
    """Active mapping rules (trigger_code -> action) — the published rule
    map the intake pipeline dispatches against (Setări → Reguli Dispo).

    Tenant-scoped: `company_id` is a REQUIRED query param. Without it (or
    with a non-integer value) this 400s rather than leaking every company's
    rules — the result is always filtered to the one requested tenant.
    """
    auth_err = _check_intake_auth()
    if auth_err is not None:
        return auth_err

    raw_company_id = request.args.get('company_id')
    try:
        if raw_company_id is None or raw_company_id == '':
            raise ValueError('company_id query param is required')
        company_id = int(raw_company_id)
    except (ValueError, TypeError):
        return jsonify({'error': 'company_id query param is required and must be an integer'}), 400

    try:
        rules = MappingRuleRepository().get_active_rules(company_id=company_id)
        # Task 5c: the status->role map so jarvis-alpha can push only the
        # statuses that matter (a car entering the flow / Curtici stock / the
        # status to report back as Livrat dealer).
        status_map = DispoStatusRepository().get_role_map(company_id)
        return jsonify({'rules': rules, 'status_map': status_map}), 200
    except Exception as e:
        logger.error(f'Fetching active mapping rules failed: {e}', exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/intake/events', methods=['GET'])
@login_required
@logistics_required
def list_intake_events():
    """Recent intake event log for the caller's company — Setări →
    Sincronizare panel's event log. Browser-facing (`@login_required` +
    `@logistics_required`, company from current_user), unlike the
    shared-secret jarvis-alpha feed routes above (the POST on this same
    `/intake/events` path, and GET /intake/mapping), which must stay
    ungated so jarvis-alpha can call them server-to-server."""
    company_id = _user_company_id()
    try:
        events = IntakeEventRepository().list_recent(company_id, _SYNC_EVENTS_LIMIT)
        return jsonify({'events': events}), 200
    except Exception as e:
        logger.error('Intake events list failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/intake/simulate', methods=['POST'])
@login_required
@logistics_required
def simulate_intake_event():
    """Build a demo `Transport in derulare` event for the caller's own
    company and run it through the REAL apply_event() pipeline — Setări →
    Sincronizare's "Simulează eveniment Dispo" button. This is not a
    stub/fake response: a simulated event creates a genuine vehicle +
    Recepție task exactly like a real jarvis-alpha delivery would, and is
    logged to logistics_intake_events like any other event.
    """
    company_id = _user_company_id()
    order_ref = f'SIM-{uuid.uuid4().hex[:8].upper()}'
    event = {
        'order_ref': order_ref,
        'code': _SIMULATE_EVENT_CODE,
        'event_ts': int(time.time()),
        'payload': {
            'company_id': company_id,
            'destinatie': 'Intern',
        },
    }
    try:
        outcome = apply_event(event)
        return jsonify({'result': outcome, 'event': event}), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except PermissionError as e:
        return jsonify({'error': str(e)}), 403
    except Exception as e:
        logger.error('Intake simulate failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
