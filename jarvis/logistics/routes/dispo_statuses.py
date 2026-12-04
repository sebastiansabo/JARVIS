"""Dispo-status catalog + role-map routes (Task 5c, D1).

Two surfaces, two auth models — same split as routes/intake.py:
  - `PUT /api/logistics/intake/statuses` is the jarvis-alpha feed publishing
    its status catalog: server-to-server, fail-closed shared-secret auth
    (`_check_intake_auth`, reused from intake.py), company_id in the body.
  - `GET /api/logistics/dispo-statuses` and `PUT .../dispo-statuses/map` are
    browser-facing Setări (`@login_required` + `@logistics_required`), company
    from `current_user` — never a query param, so one tenant can't read or
    rewrite another's mapping.

No SQL here (repo convention) — everything goes through
DispoStatusRepository.
"""
import logging

from flask import jsonify, request
from flask_login import login_required

from logistics import logistics_bp
from logistics.repositories.dispo_status_repository import DISPO_ROLES, DispoStatusRepository
from .intake import _check_intake_auth
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_repo = DispoStatusRepository()


def _catalog_payload(company_id):
    """The shape both browser-facing routes return: catalog + role map + the
    mapped-but-missing warning list."""
    return {
        'catalog': _repo.get_catalog(company_id),
        'status_map': _repo.get_role_map(company_id),
        'missing_in_dispo': _repo.missing_in_dispo(company_id),
    }


@logistics_bp.route('/api/logistics/intake/statuses', methods=['PUT'])
def put_intake_statuses():
    """jarvis-alpha publishes its Dispo status catalog for a company. Shared-
    secret auth (identical to the feed routes); body {company_id, statuses:
    [str]}. Idempotent full replace, order preserved. Never deletes a mapped
    status from the role map — only the catalog is rewritten."""
    auth_err = _check_intake_auth()
    if auth_err is not None:
        return auth_err

    body = request.get_json(silent=True) or {}
    raw_company_id = body.get('company_id')
    statuses = body.get('statuses')
    if not isinstance(raw_company_id, int) or isinstance(raw_company_id, bool):
        return jsonify({'error': 'company_id is required and must be an integer'}), 400
    if not isinstance(statuses, list) or not all(isinstance(s, str) for s in statuses):
        return jsonify({'error': 'statuses must be a list of strings'}), 400

    try:
        saved = _repo.replace_catalog(raw_company_id, statuses)
        return jsonify({'statuses': saved}), 200
    except Exception as e:
        logger.error('Dispo status catalog write failed (company_id=%r): %s',
                     raw_company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/dispo-statuses', methods=['GET'])
@login_required
@logistics_required
def get_dispo_statuses():
    """Setări → Statusuri Dispo: the caller's own-company catalog, the role
    map, and the mapped-but-missing warning list."""
    company_id = _user_company_id()
    try:
        return jsonify(_catalog_payload(company_id)), 200
    except Exception as e:
        logger.error('Dispo statuses read failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/dispo-statuses/map', methods=['PUT'])
@login_required
@logistics_required
def put_dispo_status_map():
    """Admin maps the statuses that play one role (full swap for that role).
    Body {role, statuses: [str]}. Own-company only (company from
    current_user). A status need not be in the catalog (manual entry)."""
    body = request.get_json(silent=True) or {}
    role = body.get('role')
    statuses = body.get('statuses')
    if role not in DISPO_ROLES:
        return jsonify({'error': 'unknown_role', 'roles': list(DISPO_ROLES)}), 400
    if not isinstance(statuses, list) or not all(isinstance(s, str) for s in statuses):
        return jsonify({'error': 'statuses must be a list of strings'}), 400

    company_id = _user_company_id()
    from flask_login import current_user
    updated_by = getattr(current_user, 'id', None)
    try:
        _repo.set_role_statuses(company_id, role, statuses, updated_by=updated_by)
        return jsonify(_catalog_payload(company_id)), 200
    except Exception as e:
        logger.error('Dispo status map write failed (company_id=%r, role=%r): %s',
                     company_id, role, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
