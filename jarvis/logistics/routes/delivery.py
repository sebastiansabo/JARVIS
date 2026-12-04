"""Delivery-surface routes (Task 7, R10/R11/R16). Behind
delivery_surface_required (D7): reachable by a full logistics user OR a Sales
user with only can_request_delivery. Own-company writes only. No SQL here —
services/delivery.py orchestrates; MoveError maps to 400 {error: code}.
"""
import logging
from datetime import date

from flask import jsonify, request
from flask_login import login_required, current_user

from logistics import logistics_bp
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services import delivery as delivery_service
from logistics.services.moves import MoveError
from .vehicles import _user_company_id, delivery_surface_required

logger = logging.getLogger('jarvis.logistics')

_vehicle_repo = LogisticsVehicleRepository()


def _actor():
    return getattr(current_user, 'name', None) or getattr(current_user, 'email', None) or 'user:unknown'


def _parse_date(raw):
    try:
        return date.fromisoformat(raw)
    except (TypeError, ValueError):
        return None


def _own_vehicle_or_error(vehicle_id):
    """Return (vehicle, None) when the caller may act on it, else (None,
    (response, status))."""
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        return None, (jsonify({'error': f'vehicle {vehicle_id} not found'}), 400)
    caller = _user_company_id()
    if caller is None or vehicle.get('company_id') != caller:
        return None, (jsonify({'error': 'Forbidden'}), 403)
    return vehicle, None


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/delivery-request', methods=['POST'])
@login_required
@delivery_surface_required
def create_delivery_request_route(vehicle_id):
    """Sales requests delivery preparation. Body: {delivery_date (YYYY-MM-DD),
    sales_user_id?, accessories?: [str]}. A sub-2-day date is accepted with a
    `delivery_notice_short` warning (never rejected)."""
    _, err = _own_vehicle_or_error(vehicle_id)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    delivery_date = _parse_date(body.get('delivery_date'))
    if delivery_date is None:
        return jsonify({'error': 'delivery_date (YYYY-MM-DD) is required'}), 400
    accessories = body.get('accessories') or []
    if not isinstance(accessories, list):
        return jsonify({'error': 'accessories must be a list'}), 400

    try:
        req, warnings = delivery_service.create_delivery_request(
            vehicle_id=vehicle_id, delivery_date=delivery_date,
            sales_user_id=body.get('sales_user_id'),
            requested_by=getattr(current_user, 'id', None),
            accessories=accessories, actor=_actor(),
        )
        return jsonify({'request': req, 'warnings': warnings}), 201
    except MoveError as e:
        return jsonify({'error': e.code}), 400
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error('Delivery request failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/delivery-request/date', methods=['PATCH'])
@login_required
@delivery_surface_required
def change_delivery_date_route(vehicle_id):
    """Reschedule the active request. Body: {delivery_date, reason?}. A sub-2-day
    new date re-warns; the change never clears a blocker or a task status."""
    _, err = _own_vehicle_or_error(vehicle_id)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    new_date = _parse_date(body.get('delivery_date'))
    if new_date is None:
        return jsonify({'error': 'delivery_date (YYYY-MM-DD) is required'}), 400

    try:
        req, warnings = delivery_service.change_delivery_date(
            vehicle_id=vehicle_id, new_date=new_date, reason=body.get('reason'), actor=_actor(),
        )
        return jsonify({'request': req, 'warnings': warnings}), 200
    except MoveError as e:
        return jsonify({'error': e.code}), 400
    except Exception as e:
        logger.error('Delivery date change failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
