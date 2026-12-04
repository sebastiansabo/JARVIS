"""Utilizatori route — Setări → Utilizatori, a read-only view of the
caller's own company's users + role (Task 12 of the workspace plan).

Same surface as routes/vehicles.py — gated by `@login_required`, with the
acting company resolved from `current_user` via the shared
`_user_company_id()` helper (imported from vehicles.py).

No SQL here (per repo convention) — the single query goes through
`LogisticsUserRepository`, which never selects password_hash (see that
repo's docstring). Read-only: there is no create/update/delete here —
logistics never owns or mutates the shared `users` table.
"""
import logging

from flask import jsonify, request
from flask_login import login_required

from logistics import logistics_bp
from logistics.repositories.group_repository import GROUPS, GroupRepository
from logistics.repositories.user_repository import LogisticsUserRepository
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_user_repo = LogisticsUserRepository()
_group_repo = GroupRepository()


@logistics_bp.route('/api/logistics/users', methods=['GET'])
@login_required
@logistics_required
def list_users():
    """The caller's own company's users (id, name, email, phone,
    is_active, role) — company_id is never a query param, it always comes
    from current_user, so a request can't read another tenant's users by
    passing a different id."""
    company_id = _user_company_id()
    try:
        users = _user_repo.list_by_company(company_id)
        return jsonify({'users': users}), 200
    except Exception as e:
        logger.error('Users list failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/groups/<group>/members', methods=['GET'])
@login_required
@logistics_required
def list_group_members(group):
    """The caller's own company's members of a Parc role-group (D6)."""
    if group not in GROUPS:
        return jsonify({'error': 'unknown_group'}), 400
    company_id = _user_company_id()
    try:
        return jsonify({'members': _group_repo.members(company_id, group)}), 200
    except Exception as e:
        logger.error('Group members read failed (group=%r): %s', group, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/groups/<group>/members', methods=['PUT'])
@login_required
@logistics_required
def set_group_members(group):
    """Replace a Parc role-group's membership (full swap). Full logistics
    access required; only the caller's OWN-company users may be added — a
    user_id outside the caller's company is a 400, never silently dropped."""
    if group not in GROUPS:
        return jsonify({'error': 'unknown_group'}), 400

    body = request.get_json(silent=True) or {}
    raw_ids = body.get('user_ids', [])
    if not isinstance(raw_ids, list):
        return jsonify({'error': 'user_ids must be a list'}), 400
    try:
        user_ids = [int(u) for u in raw_ids]
    except (TypeError, ValueError):
        return jsonify({'error': 'user_ids must be integers'}), 400

    company_id = _user_company_id()
    try:
        own_ids = {u['id'] for u in _user_repo.list_by_company(company_id)}
        foreign = [u for u in user_ids if u not in own_ids]
        if foreign:
            return jsonify({'error': 'user_not_in_company', 'user_ids': foreign}), 400
        members = _group_repo.replace_members(company_id, group, user_ids)
        return jsonify({'members': members}), 200
    except Exception as e:
        logger.error('Group members write failed (group=%r): %s', group, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
