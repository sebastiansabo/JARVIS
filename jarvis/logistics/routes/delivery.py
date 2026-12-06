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
from logistics.repositories.accessory_repository import AccessoryRepository
from logistics.repositories.group_repository import GroupRepository
from logistics.repositories.user_repository import LogisticsUserRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services import delivery as delivery_service
from logistics.services import readiness
from logistics.services.moves import MoveError
from .vehicles import _user_company_id, delivery_surface_required, logistics_required

logger = logging.getLogger('jarvis.logistics')

_vehicle_repo = LogisticsVehicleRepository()
_user_repo = LogisticsUserRepository()
_group_repo = GroupRepository()
_accessory_repo = AccessoryRepository()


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


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/delivery', methods=['GET'])
@login_required
@delivery_surface_required
def get_delivery_detail_route(vehicle_id):
    """Read the delivery surface for a vehicle (Livrare tab): the active
    request, the readiness blockers, and the accessories."""
    _, err = _own_vehicle_or_error(vehicle_id)
    if err:
        return err
    try:
        detail = delivery_service.get_delivery_detail(vehicle_id)
        # R12: only Dispo may set the warranty (= plates) date — the Livrare
        # surface renders that field editable only when this is true.
        detail['is_dispo'] = _group_repo.is_member(getattr(current_user, 'id', None), 'Dispo')
        return jsonify(detail), 200
    except Exception as e:
        logger.error('Delivery detail failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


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

    # sales_user_id must be a user in the caller's OWN company (IDOR guard) —
    # a Sales-only caller can otherwise pin another tenant's user onto the car.
    sales_user_id = body.get('sales_user_id')
    if sales_user_id is not None:
        try:
            sales_user_id = int(sales_user_id)
        except (TypeError, ValueError):
            return jsonify({'error': 'sales_user_id must be an integer'}), 400
        own_ids = {u['id'] for u in _user_repo.list_by_company(_user_company_id())}
        if sales_user_id not in own_ids:
            return jsonify({'error': 'Forbidden'}), 403

    try:
        req, warnings = delivery_service.create_delivery_request(
            vehicle_id=vehicle_id, delivery_date=delivery_date,
            sales_user_id=sales_user_id,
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


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/delivery-request/warranty', methods=['PATCH'])
@login_required
@delivery_surface_required
def set_warranty_route(vehicle_id):
    """Dispo sets the warranty start date (R12, D6) — which IS the plates date.
    Restricted to the Dispo group."""
    _, err = _own_vehicle_or_error(vehicle_id)
    if err:
        return err
    if not _group_repo.is_member(getattr(current_user, 'id', None), 'Dispo'):
        return jsonify({'error': 'Doar grupul Dispo poate seta data garanției'}), 403
    body = request.get_json(silent=True) or {}
    warranty_date = _parse_date(body.get('warranty_start_date'))
    if warranty_date is None:
        return jsonify({'error': 'warranty_start_date (YYYY-MM-DD) is required'}), 400
    try:
        req = delivery_service.set_warranty(vehicle_id, warranty_date, _actor())
        return jsonify({'request': req}), 200
    except MoveError as e:
        return jsonify({'error': e.code}), 400
    except Exception as e:
        logger.error('Warranty set failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/delivery-request/documents', methods=['PATCH'])
@login_required
@delivery_surface_required
def link_delivery_documents_route(vehicle_id):
    """Link the fiscal certificate / insurance documents onto the request
    (R12). Body: {fiscal_cert_document_id?, insurance_document_id?}."""
    _, err = _own_vehicle_or_error(vehicle_id)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        req = delivery_service.link_documents(
            vehicle_id,
            fiscal_cert_document_id=body.get('fiscal_cert_document_id'),
            insurance_document_id=body.get('insurance_document_id'),
            actor=_actor(),
        )
        return jsonify({'request': req}), 200
    except MoveError as e:
        return jsonify({'error': e.code}), 400
    except Exception as e:
        logger.error('Document link failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/accessories', methods=['POST'])
@login_required
@delivery_surface_required
def add_accessories_route(vehicle_id):
    """Sales adds the ordered-accessories list (R15). Body: {names: [str]}."""
    _, err = _own_vehicle_or_error(vehicle_id)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    names = body.get('names')
    if names is None and body.get('name'):
        names = [body['name']]
    if not isinstance(names, list) or not names:
        return jsonify({'error': 'names (non-empty list) is required'}), 400
    try:
        created = delivery_service.add_accessories(vehicle_id, [str(n) for n in names], _actor())
        return jsonify({'accessories': created}), 201
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error('Add accessories failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/ready', methods=['POST'])
@login_required
@logistics_required
def mark_ready_route(vehicle_id):
    """Mark a car `Pregătit de predare` and move it to the delivery area
    (R17). Logistică group only. Body: {position_id}. 400 with the open blocker
    list when the car isn't ready."""
    _, err = _own_vehicle_or_error(vehicle_id)
    if err:
        return err
    if not _group_repo.is_member(getattr(current_user, 'id', None), 'Logistică'):
        return jsonify({'error': 'Doar grupul Logistică poate marca gata de predare'}), 403
    body = request.get_json(silent=True) or {}
    position_id = body.get('position_id')
    if not isinstance(position_id, int) or isinstance(position_id, bool):
        return jsonify({'error': 'position_id is required'}), 400
    try:
        updated = readiness.mark_ready(vehicle_id, _actor(), position_id)
        return jsonify({'vehicle': updated}), 200
    except MoveError as e:
        resp = {'error': e.code}
        if e.details:
            resp.update(e.details)  # the open blocker list for not_ready
        return jsonify(resp), 400
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error('Mark ready failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/delivered', methods=['POST'])
@login_required
@logistics_required
def mark_delivered_route(vehicle_id):
    """Mark a car `Predat` (handed to the client) and enqueue the
    `Livrat client` outbound event — the Predat terminus of the stage board.
    Logistică group only. 400 `not_ready_for_delivery` when the car isn't
    `Pregătit de predare`."""
    _, err = _own_vehicle_or_error(vehicle_id)
    if err:
        return err
    if not _group_repo.is_member(getattr(current_user, 'id', None), 'Logistică'):
        return jsonify({'error': 'Doar grupul Logistică poate marca predat'}), 403
    try:
        updated = readiness.mark_delivered(vehicle_id, _actor())
        return jsonify({'vehicle': updated}), 200
    except MoveError as e:
        return jsonify({'error': e.code}), 400
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error('Mark delivered failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/accessories/<int:accessory_id>', methods=['PATCH'])
@login_required
@logistics_required
def set_accessory_status_route(accessory_id):
    """Logistics sets an accessory's status (R15). Body: {status, eta?}.
    Own-company only."""
    accessory = _accessory_repo.get_by_id(accessory_id)
    if accessory is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or accessory.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403
    body = request.get_json(silent=True) or {}
    status = body.get('status')
    if status not in ('Comandat', 'Accesoriu nepregătit', 'În mașină'):
        return jsonify({'error': 'invalid status'}), 400
    try:
        updated = delivery_service.set_accessory_status(
            accessory_id, status, eta=body.get('eta'),
            checked_by=getattr(current_user, 'id', None), actor=_actor(),
        )
        return jsonify({'accessory': updated}), 200
    except Exception as e:
        logger.error('Set accessory status failed (accessory_id=%s): %s', accessory_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
