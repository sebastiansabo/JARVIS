"""Checklisturi routes — Setări → Checklisturi, one checklist per
destinație (Task 9 of the workspace plan).

Same surface as routes/vehicles.py — gated by `@login_required`, with the
acting company resolved from `current_user` via the shared
`_user_company_id()` helper (imported from vehicles.py).

No SQL here (per repo convention) — every read/write goes through
`ChecklistRepository`. There's no numeric id in the URL to guard here:
the natural key is `(company_id, destinatie)`, and `company_id` always
comes from current_user (never the client) — so every write is
inherently company-scoped, with no separate cross-tenant check needed.

Default seed: a brand-new company has no checklists yet, so the first
`GET` seeds the four destinație defaults before returning the list.
"""
import logging

from flask import request, jsonify
from flask_login import login_required

from logistics import logistics_bp
from logistics.repositories.checklist_repository import ChecklistRepository
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_checklist_repo = ChecklistRepository()

# Exact enum per the design spec's "Destinație" axis.
_VALID_DESTINATII = ('Intern', 'AAP', 'Export', 'Expunere')

# Seeded once per company, the first time its Checklisturi list is ever
# empty. Item shape {label, done} matches the convention already
# established by tests/logistics/test_setari_schema.py's direct
# ChecklistRepository calls.
_DEFAULT_CHECKLIST_ITEMS = {
    'Intern': ['Inspecție PDI', 'Documente de livrare'],
    'AAP': ['Recondiționare AAP', 'Programare RAR', 'Dosar comercial'],
    'Export': ['Documente de export', 'Inspecție tehnică'],
    'Expunere': ['Pregătire pentru expunere', 'Inspecție PDI'],
}


def _as_item_dicts(labels):
    return [{'label': label, 'done': False} for label in labels]


def _seed_default_checklists(company_id):
    for destinatie, labels in _DEFAULT_CHECKLIST_ITEMS.items():
        _checklist_repo.upsert_for_destinatie(company_id, destinatie, _as_item_dicts(labels))
    return _checklist_repo.list_by_company(company_id)


@logistics_bp.route('/api/logistics/checklists', methods=['GET'])
@login_required
@logistics_required
def list_checklists():
    """All checklists (one per destinație) for the caller's company,
    seeding the four defaults on first use (see module docstring)."""
    company_id = _user_company_id()
    try:
        checklists = _checklist_repo.list_by_company(company_id)
        if not checklists:
            checklists = _seed_default_checklists(company_id)
        return jsonify({'checklists': checklists}), 200
    except Exception as e:
        logger.error('Checklists list failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/checklists/<destinatie>', methods=['PUT'])
@login_required
@logistics_required
def update_checklist(destinatie):
    """Set the full items[] for one destinatie's checklist (upsert —
    idempotent, never duplicates; see ChecklistRepository.
    upsert_for_destinatie's docstring). Body: {items: [...]}."""
    company_id = _user_company_id()
    if destinatie not in _VALID_DESTINATII:
        return jsonify({'error': f'destinatie must be one of {list(_VALID_DESTINATII)}'}), 400

    body = request.get_json(silent=True) or {}
    items = body.get('items')
    if not isinstance(items, list):
        return jsonify({'error': 'items must be a list'}), 400

    try:
        checklist = _checklist_repo.upsert_for_destinatie(company_id, destinatie, items)
        return jsonify({'checklist': checklist}), 200
    except Exception as e:
        logger.error('Checklist update failed (destinatie=%r, company_id=%r): %s', destinatie, company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
