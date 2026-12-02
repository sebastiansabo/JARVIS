"""Îngrijire (care programs) CRUD routes — Setări → Îngrijire, recurring
custody care routines (Task 10 of the workspace plan).

Same surface as routes/vehicles.py — gated by `@login_required`, with the
acting company resolved from `current_user` via the shared
`_user_company_id()` helper (imported from vehicles.py).

No SQL here (per repo convention) — every query/write goes through
`CareProgramRepository`. Exception mapping mirrors routes/vehicles.py's
documented convention: `ValueError -> 400`, extended with the two
DB-constraint cases a malformed body can hit on create/update:
  psycopg2.IntegrityError (duplicate/FK, etc.) -> 400
  psycopg2.DataError      (over-length/malformed value) -> 400
anything else -> 500 (logged). Both must be caught ahead of a DB-level
constraint violation surfacing as an uncaught 500 — this is validation
the DB enforces, not an unexpected server error.

Default seed: a brand-new company has no care programs yet, so the first
`GET` seeds the two defaults before returning the list.
"""
import logging

import psycopg2
from flask import request, jsonify
from flask_login import login_required

from logistics import logistics_bp
from logistics.repositories.care_program_repository import CareProgramRepository
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_care_repo = CareProgramRepository()

# Seeded once per company, the first time its Îngrijire list is ever
# empty. approval_state is also the table's own DB default, but it's set
# explicitly here to match the design spec's literal seed values.
_DEFAULT_CARE_PROGRAMS = (
    {'name': 'Verificare baterie 12 V', 'interval_days': 14, 'unit': 'V', 'approval_state': 'Așteaptă aprobare'},
    {'name': 'Verificare încărcare tracțiune', 'interval_days': 7, 'unit': '%', 'approval_state': 'Așteaptă aprobare'},
)


def _seed_default_care_programs(company_id):
    for default in _DEFAULT_CARE_PROGRAMS:
        _care_repo.create({**default, 'company_id': company_id})
    return _care_repo.list(company_id)


@logistics_bp.route('/api/logistics/care-programs', methods=['GET'])
@login_required
@logistics_required
def list_care_programs():
    """All care programs for the caller's company, seeding the two
    defaults on first use (see module docstring)."""
    company_id = _user_company_id()
    try:
        programs = _care_repo.list(company_id)
        if not programs:
            programs = _seed_default_care_programs(company_id)
        return jsonify({'care_programs': programs}), 200
    except Exception as e:
        logger.error('Care programs list failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/care-programs', methods=['POST'])
@login_required
@logistics_required
def create_care_program():
    """Create a care program under the caller's own company. Body: {name,
    interval_days?, unit?, requires_measured_result?, approval_state?,
    is_active?}. `company_id` always comes from current_user."""
    company_id = _user_company_id()
    body = request.get_json(silent=True) or {}
    data = {**body, 'company_id': company_id}
    try:
        program = _care_repo.create(data)
        return jsonify({'care_program': program}), 201
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except psycopg2.IntegrityError:
        return jsonify({'error': 'Date duplicate'}), 400
    except psycopg2.DataError:
        return jsonify({'error': 'Date invalide'}), 400
    except Exception as e:
        logger.error('Care program create failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/care-programs/<int:program_id>', methods=['PUT'])
@login_required
@logistics_required
def update_care_program(program_id):
    """Update a care program. Company-scoped: a program owned by another
    tenant 404s (CareProgramRepository.update() can't tell "not found"
    from "not yours" either, since both share the same WHERE clause — a
    404 here doesn't leak which case it was)."""
    company_id = _user_company_id()
    body = request.get_json(silent=True) or {}
    try:
        program = _care_repo.update(program_id, body, company_id)
        if program is None:
            return jsonify({'error': f'care program {program_id} not found'}), 404
        return jsonify({'care_program': program}), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except psycopg2.IntegrityError:
        return jsonify({'error': 'Date duplicate'}), 400
    except psycopg2.DataError:
        return jsonify({'error': 'Date invalide'}), 400
    except Exception as e:
        logger.error('Care program update failed (program_id=%r, company_id=%r): %s', program_id, company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/care-programs/<int:program_id>', methods=['DELETE'])
@login_required
@logistics_required
def delete_care_program(program_id):
    """Delete a care program. Company-scoped (see update_care_program's
    docstring)."""
    company_id = _user_company_id()
    try:
        deleted = _care_repo.delete(program_id, company_id)
        if deleted == 0:
            return jsonify({'error': f'care program {program_id} not found'}), 404
        return jsonify({'result': 'deleted'}), 200
    except Exception as e:
        logger.error('Care program delete failed (program_id=%r, company_id=%r): %s', program_id, company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
