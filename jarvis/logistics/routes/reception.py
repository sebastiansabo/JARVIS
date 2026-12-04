"""Yard reception routes — the browser-facing VIN lookup and the unmatched
("în clarificare") reception (Task 3, R1/R2).

Gated by @login_required + @logistics_required, with the acting company
resolved from current_user (never a query param) — a VIN is only ever
resolved within the caller's own tenant. No SQL here (repo convention); the
unmatched write is orchestrated by services/reception.py in one transaction.
"""
import logging

from flask import jsonify, request
from flask_login import login_required, current_user

from logistics import logistics_bp
from logistics.repositories.dispo_stock_repository import DispoStockRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services import notifications
from logistics.services import reception as reception_service
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_vehicle_repo = LogisticsVehicleRepository()
_task_repo = TaskRepository()
_dispo_stock_repo = DispoStockRepository()

_ETAPA_IN_TRANZIT = 'În tranzit'


def _actor():
    return getattr(current_user, 'name', None) or getattr(current_user, 'email', None) or 'user:unknown'


@logistics_bp.route('/api/logistics/reception/lookup', methods=['GET'])
@login_required
@logistics_required
def reception_lookup():
    """Resolve a VIN scanned/typed on the yard to one of four outcomes
    (own-company only):
      - 'tranzit' : an in-transit vehicle + its open Recepție task;
      - 'parc'    : a vehicle already received (past 'În tranzit');
      - 'curtici' : a VIN only in the Dispo Curtici-stock mirror (+ its row);
      - 'none'    : unknown here.
    """
    vin = (request.args.get('vin') or '').strip().upper()
    if not vin:
        return jsonify({'error': 'vin is required'}), 400
    company_id = _user_company_id()

    try:
        vehicle = _vehicle_repo.get_vehicle_by_vin(vin, company_id)
        if vehicle is not None:
            if vehicle.get('etapa_parc') == _ETAPA_IN_TRANZIT:
                task = _task_repo.get_open_reception_task(vehicle['id'])
                return jsonify({'match': 'tranzit', 'vehicle': vehicle, 'task': task}), 200
            return jsonify({'match': 'parc', 'vehicle': vehicle}), 200

        dispo = _dispo_stock_repo.get_by_vin(company_id, vin)
        if dispo is not None:
            return jsonify({'match': 'curtici', 'dispo': dispo}), 200

        return jsonify({'match': 'none'}), 200
    except Exception as e:
        logger.error('Reception lookup failed (vin=%r): %s', vin, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/reception/unmatched', methods=['POST'])
@login_required
@logistics_required
def reception_unmatched():
    """Receive a car whose VIN is not (yet) in the feed (R2): create the
    placeholder vehicle ('VIN:<vin>', 'În clarificare') + an open Recepție
    task, and notify the Dispo group to clarify the position. Idempotent on
    the VIN."""
    body = request.get_json(silent=True) or {}
    vin = (body.get('vin') or '').strip().upper()
    if not vin:
        return jsonify({'error': 'vin is required'}), 400
    company_id = _user_company_id()

    try:
        vehicle, task, created = reception_service.create_unmatched_reception(
            vin=vin,
            cmr_document=body.get('cmr_document'),
            note=body.get('note'),
            company_id=company_id,
            actor=_actor(),
        )
        if created:
            notifications.notify_group(
                company_id, 'Dispo',
                title='Recepție în clarificare',
                message=f'Mașina cu VIN {vin} a fost recepționată fără comandă Dispo — '
                        f'poziția trebuie clarificată.',
            )
        status = 201 if created else 200
        return jsonify({'vehicle': vehicle, 'task': task, 'created': created}), status
    except Exception as e:
        logger.error('Unmatched reception failed (vin=%r): %s', vin, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
