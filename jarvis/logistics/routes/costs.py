"""Fișa → Costuri: add/delete the logistics-own cost lines on a vehicle.

Browser-facing (gated by @login_required + @logistics_required). Writes stay
strictly own-company — `vehicle.company_id == current_user.company_id` — mirroring
routes/tasks.py::create_task_route (the cross-company tenant switcher is read-only).
Delete is scoped to the cost row's own stamped company_id.
"""
import logging

from flask import request, jsonify
from flask_login import login_required, current_user

from logistics import logistics_bp
from logistics.repositories.cost_repository import LogisticsCostRepository
from .vehicles import _user_company_id, logistics_required, _vehicle_repo

logger = logging.getLogger('jarvis.logistics')

_cost_repo = LogisticsCostRepository()


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/costs', methods=['POST'])
@login_required
@logistics_required
def create_vehicle_cost(vehicle_id):
    """Add a logistics cost to a vehicle. Own-company only. Body:
    `{cost_type, amount?, currency?, description?, incurred_on?}`."""
    body = request.get_json(silent=True) or {}
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or vehicle.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403
    if not body.get('cost_type'):
        return jsonify({'error': 'cost_type is required'}), 400
    try:
        cost = _cost_repo.create({
            'vehicle_id': vehicle_id,
            'company_id': caller,
            'cost_type': body.get('cost_type'),
            'amount': body.get('amount') or 0,
            'currency': body.get('currency') or 'RON',
            'description': body.get('description'),
            'incurred_on': body.get('incurred_on'),
            'created_by': getattr(current_user, 'id', None),
        })
        return jsonify({'cost': cost}), 201
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error('Cost create failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/costs/<int:cost_id>', methods=['DELETE'])
@login_required
@logistics_required
def delete_vehicle_cost(cost_id):
    """Delete a logistics cost — only by a caller in the cost's own company."""
    cost = _cost_repo.get_by_id(cost_id)
    if cost is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or cost.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403
    _cost_repo.delete(cost_id)
    return jsonify({'deleted': cost_id}), 200
