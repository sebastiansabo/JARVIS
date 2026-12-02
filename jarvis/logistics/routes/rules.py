"""Reguli (mapping rules) CRUD routes — Setări → Reguli editor (Task 7 of
the workspace plan).

Same surface as routes/vehicles.py — gated by `@login_required`, with the
acting company resolved from `current_user` via the shared
`_user_company_id()` helper (imported from vehicles.py).

No SQL here (per repo convention) — every query/write goes through
`MappingRuleRepository`. Exception mapping mirrors routes/vehicles.py's
documented convention: `ValueError -> 400`, extended with the two
DB-constraint cases a malformed body can hit on create/update:
  psycopg2.IntegrityError (duplicate/FK, etc.) -> 400
  psycopg2.DataError      (over-length/malformed value) -> 400
anything else -> 500 (logged). Both must be caught ahead of a DB-level
constraint violation surfacing as an uncaught 500 — this is validation
the DB enforces, not an unexpected server error.

Default seed: a brand-new company has no rules of its own yet, so the
first `GET` seeds two defaults (mirroring the two trigger_codes
`services/rules.py` already knows how to dispatch) before returning the
list — the Setări → Reguli screen is never empty on first load.
"""
import logging

import psycopg2
from flask import request, jsonify
from flask_login import current_user, login_required

from logistics import logistics_bp
from logistics.repositories.mapping_rule_repository import MappingRuleRepository
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_rule_repo = MappingRuleRepository()

# Seeded once per company, the first time its Reguli list is ever empty.
# trigger_code values match services/rules.py's RULES dict exactly — these
# are the two events the intake pipeline already knows how to handle.
_DEFAULT_RULES = (
    {
        'name': 'Transport către parc',
        'trigger_code': 'Transport in derulare',
        'mode': 'Simulare',
        'rev': 1,
        'is_active': True,
        'actions': {'create_vehicle': True, 'open_task': 'Recepție'},
    },
    {
        'name': 'Actualizare ETA',
        'trigger_code': 'ETA actualizat',
        'mode': 'Simulare',
        'rev': 1,
        'is_active': True,
        'actions': {'update_task': 'due_at'},
    },
)


def _seed_default_rules(company_id):
    for default in _DEFAULT_RULES:
        _rule_repo.create({**default, 'company_id': company_id})
    return _rule_repo.list_by_company(company_id)


@logistics_bp.route('/api/logistics/rules', methods=['GET'])
@login_required
@logistics_required
def list_rules():
    """All mapping rules for the caller's company, seeding the two
    defaults on first use (see module docstring)."""
    company_id = _user_company_id()
    try:
        rules = _rule_repo.list_by_company(company_id)
        if not rules:
            rules = _seed_default_rules(company_id)
        return jsonify({'rules': rules}), 200
    except Exception as e:
        logger.error('Rules list failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/rules', methods=['POST'])
@login_required
@logistics_required
def create_rule():
    """Create a rule under the caller's own company. Body: {name?,
    trigger_code, actions?, rev?, mode?, is_active?}. `company_id` and
    `created_by` always come from current_user (not the client), both
    listed last in the dict so a client-supplied value in the body can
    never win -- `created_by` stays in MAPPING_RULE_CREATE_FIELDS (the repo
    whitelist) but is always overwritten here from the session, so the
    audit trail can't be forged by the caller."""
    company_id = _user_company_id()
    body = request.get_json(silent=True) or {}
    data = {**body, 'company_id': company_id, 'created_by': getattr(current_user, 'id', None)}
    try:
        rule = _rule_repo.create(data)
        return jsonify({'rule': rule}), 201
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except psycopg2.IntegrityError:
        return jsonify({'error': 'Date duplicate'}), 400
    except psycopg2.DataError:
        return jsonify({'error': 'Date invalide'}), 400
    except Exception as e:
        logger.error('Rule create failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/rules/<int:rule_id>', methods=['PUT'])
@login_required
@logistics_required
def update_rule(rule_id):
    """Update a rule. Company-scoped: a rule owned by another tenant 404s
    (MappingRuleRepository.update() can't tell "not found" from "not
    yours" either, since both share the same WHERE clause — a 404 here
    doesn't leak which case it was)."""
    company_id = _user_company_id()
    body = request.get_json(silent=True) or {}
    try:
        rule = _rule_repo.update(rule_id, body, company_id)
        if rule is None:
            return jsonify({'error': f'rule {rule_id} not found'}), 404
        return jsonify({'rule': rule}), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except psycopg2.IntegrityError:
        return jsonify({'error': 'Date duplicate'}), 400
    except psycopg2.DataError:
        return jsonify({'error': 'Date invalide'}), 400
    except Exception as e:
        logger.error('Rule update failed (rule_id=%r, company_id=%r): %s', rule_id, company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/rules/<int:rule_id>', methods=['DELETE'])
@login_required
@logistics_required
def delete_rule(rule_id):
    """Delete a rule. Company-scoped (see update_rule's docstring)."""
    company_id = _user_company_id()
    try:
        deleted = _rule_repo.delete(rule_id, company_id)
        if deleted == 0:
            return jsonify({'error': f'rule {rule_id} not found'}), 404
        return jsonify({'result': 'deleted'}), 200
    except Exception as e:
        logger.error('Rule delete failed (rule_id=%r, company_id=%r): %s', rule_id, company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
