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

from flask import jsonify
from flask_login import login_required

from logistics import logistics_bp
from logistics.repositories.user_repository import LogisticsUserRepository
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_user_repo = LogisticsUserRepository()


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
