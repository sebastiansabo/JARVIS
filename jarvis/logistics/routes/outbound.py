"""Outbound-event feed for jarvis-alpha (Task 5, R6) — the server-to-server
surface jarvis-alpha polls to learn what happened in the yard (e.g. a car was
'Livrat dealer'), then acks. Shared-secret auth IDENTICAL to the intake feed
(`_check_intake_auth`), fail-closed — NOT browser-gated, never reads
current_user. company_id is an explicit param here (there is no session).
"""
import logging

from flask import jsonify, request

from logistics import logistics_bp
from logistics.repositories.outbound_event_repository import OutboundEventRepository
from .intake import _check_intake_auth

logger = logging.getLogger('jarvis.logistics')

_outbound_repo = OutboundEventRepository()

_DEFAULT_LIMIT = 100
_MAX_LIMIT = 500


def _int_arg(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@logistics_bp.route('/api/logistics/outbound/events', methods=['GET'])
def outbound_events():
    """List events for a tenant after a cursor: ?company_id=&after=&limit=.
    Returns {events, has_more}. after defaults to 0 (from the start)."""
    auth_err = _check_intake_auth()
    if auth_err is not None:
        return auth_err

    company_id = _int_arg(request.args.get('company_id'), None)
    if company_id is None:
        return jsonify({'error': 'company_id is required'}), 400
    after_id = max(0, _int_arg(request.args.get('after'), 0))
    limit = min(_MAX_LIMIT, max(1, _int_arg(request.args.get('limit'), _DEFAULT_LIMIT)))

    try:
        # Fetch one extra to decide has_more without a second query.
        rows = _outbound_repo.list_after(company_id, after_id, limit + 1)
        has_more = len(rows) > limit
        return jsonify({'events': rows[:limit], 'has_more': has_more}), 200
    except Exception as e:
        logger.error('Outbound events list failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/outbound/events/ack', methods=['POST'])
def outbound_events_ack():
    """Acknowledge delivery up to an event id: {company_id, up_to_id}. Returns
    {acked}. Idempotent — re-acking already-delivered events acks 0."""
    auth_err = _check_intake_auth()
    if auth_err is not None:
        return auth_err

    body = request.get_json(silent=True) or {}
    company_id = body.get('company_id')
    up_to_id = body.get('up_to_id')
    if not isinstance(company_id, int) or isinstance(company_id, bool):
        return jsonify({'error': 'company_id is required'}), 400
    if not isinstance(up_to_id, int) or isinstance(up_to_id, bool):
        return jsonify({'error': 'up_to_id is required'}), 400

    try:
        acked = _outbound_repo.ack(company_id, up_to_id)
        return jsonify({'acked': acked}), 200
    except Exception as e:
        logger.error('Outbound ack failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
