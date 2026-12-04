"""Derived stage-board route (Phase 2).

A READ-ONLY reflection of the Flux-01 engine: `GET /api/logistics/stages`
returns the six process-stage columns with their cards + chips, company-scoped
exactly like the Parc register (`company_id=all` / numeric / own; never wider
than permitted). No SQL here — services/stages.py derives, repositories query.
"""
import logging

from flask import jsonify
from flask_login import login_required

from logistics import logistics_bp
from logistics.services import stages as stages_service
from .vehicles import _company_filters, logistics_required

logger = logging.getLogger('jarvis.logistics')


@logistics_bp.route('/api/logistics/stages', methods=['GET'])
@login_required
@logistics_required
def list_stages_route():
    """The derived 6-column stage board — cars grouped into the Flux-01
    process stages with reception / blocker / claim chips. Tenant scope is
    resolved server-side by `_company_filters()` (same rules as the register),
    so a caller can never read a company it isn't permitted to."""
    filters = _company_filters()
    try:
        return jsonify(stages_service.list_stages(**filters)), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error('Stage board query failed (filters=%r): %s', filters, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
