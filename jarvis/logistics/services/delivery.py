"""Delivery preparation (Task 7, R10/R11/R16): Sales requests a car be
prepared for handover. A sub-2-day notice only WARNS (never rejects, D4). An
open CMR repair stores the request as provisional (no prep tasks yet); the
repair closing converts it to firm and spins up the tasks. A date change
re-derives task due dates but NEVER clears a blocker or a task status.

No SQL here — all DB access through the repositories. sync_predare runs after
every write so `predare` tracks the blockers.
"""
import logging
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from logistics import flows
from logistics.flow_steps import FLOW_ACCESSORIES_CHECK
from logistics.repositories.accessory_repository import AccessoryRepository
from logistics.repositories.damage_repository import DamageRepository
from logistics.repositories.delivery_request_repository import (
    STATUS_REQUESTED, STATUS_RESCHEDULED, DeliveryRequestRepository,
)
from logistics.repositories.accessory_repository import STATUS_NOT_READY, AccessoryRepository
from logistics.repositories.document_repository import LogisticsDocumentRepository
from logistics.repositories.history_repository import HistoryRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services import notifications, readiness
from logistics.services.moves import MoveError

_DOC_FISCAL = 'certificat_fiscal'
_DOC_INSURANCE = 'asigurare'
_doc_repo = LogisticsDocumentRepository()

logger = logging.getLogger('jarvis.logistics')

_ETAPA_IN_TRANZIT = 'În tranzit'
_SHORT_NOTICE_DAYS = 2  # calendar days (D4)
_WARN_SHORT_NOTICE = 'delivery_notice_short'

_vehicle_repo = LogisticsVehicleRepository()
_request_repo = DeliveryRequestRepository()
_task_repo = TaskRepository()
_damage_repo = DamageRepository()
_accessory_repo = AccessoryRepository()
_history_repo = HistoryRepository()


def _is_short_notice(delivery_date: date) -> bool:
    return delivery_date is not None and delivery_date < date.today() + timedelta(days=_SHORT_NOTICE_DAYS)


def _create_prep_tasks(vehicle: Dict[str, Any], delivery_date, has_accessories: bool) -> None:
    """Create the preparation tasks for a car's flow (plan §4) from the
    logistics/flows.py registry — never a hardcoded list. A destination with no
    flow entry creates NO prep tasks (readiness reports flux_nedefinit)."""
    flow = flows.get_flow(vehicle.get('destinatie'))
    if flow is None:
        return
    vehicle_id, company_id = vehicle['id'], vehicle.get('company_id')
    specs = list(flow['steps'])
    if has_accessories and flow.get('accessories_step'):
        specs.append(flow['accessories_step'])
    for flow_step, assignee, action, depends in specs:
        _task_repo.create_task({
            'vehicle_id': vehicle_id, 'company_id': company_id, 'action': action,
            'type': 'Programare', 'flow_step': flow_step, 'assignee': assignee,
            'depends_on_step': depends, 'due_at': delivery_date,
        })


def _notify_dispo_logistics(company_id: int, title: str, message: str) -> None:
    for group in ('Dispo', 'Logistică'):
        notifications.notify_group(company_id, group, title=title, message=message)


def create_delivery_request(vehicle_id: int, delivery_date: date, sales_user_id: Optional[int],
                            requested_by: Optional[int], accessories: Optional[List[str]],
                            actor: str) -> Tuple[Dict[str, Any], List[str]]:
    """Create the one active delivery request for a vehicle. Returns (request,
    warnings). Raises MoveError for a car not yet received or one that already
    has an active request."""
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        raise ValueError(f'vehicle {vehicle_id} not found')
    if vehicle.get('etapa_parc') == _ETAPA_IN_TRANZIT:
        raise MoveError('delivery_requires_received')
    if _request_repo.get_active(vehicle_id) is not None:
        raise MoveError('delivery_request_exists')

    company_id = vehicle.get('company_id')
    accessories = accessories or []
    short_notice = _is_short_notice(delivery_date)
    provisional = _damage_repo.has_open_cmr_repair(vehicle_id)

    request = _request_repo.create({
        'vehicle_id': vehicle_id, 'company_id': company_id, 'requested_by': requested_by,
        'sales_user_id': sales_user_id, 'delivery_date': delivery_date,
        'short_notice': short_notice, 'provisional': provisional, 'status': STATUS_REQUESTED,
    })

    if sales_user_id:
        _vehicle_repo.update_vehicle(vehicle_id, {'sales_user_id': sales_user_id})
    for name in accessories:
        _accessory_repo.create({'vehicle_id': vehicle_id, 'company_id': company_id,
                                'request_id': request['id'], 'name': name, 'status': 'Comandat'})
    if not provisional:
        _create_prep_tasks(vehicle, delivery_date, has_accessories=bool(accessories))

    _history_repo.record_history(
        vehicle_id, 'delivery_requested', None,
        {'delivery_date': str(delivery_date), 'short_notice': short_notice, 'provisional': provisional},
        actor=actor, company_id=company_id,
    )
    title = 'Solicitare livrare (preaviz sub 2 zile)' if short_notice else 'Solicitare livrare'
    _notify_dispo_logistics(company_id, title,
                            f'Cerere de pregătire pentru livrare la {delivery_date}.')
    readiness.sync_predare(vehicle_id)
    return request, ([_WARN_SHORT_NOTICE] if short_notice else [])


def change_delivery_date(vehicle_id: int, new_date: date, reason: Optional[str],
                         actor: str) -> Tuple[Dict[str, Any], List[str]]:
    """Reschedule the active request's date. Re-derives prep-task due dates and
    re-warns on a short notice, but NEVER changes a task status or clears a
    blocker (R16). Returns (request, warnings)."""
    request = _request_repo.get_active(vehicle_id)
    if request is None:
        raise MoveError('no_active_delivery_request')
    company_id = request.get('company_id')
    old_date = request.get('delivery_date')
    short_notice = _is_short_notice(new_date)

    _request_repo.update(request['id'], {
        'delivery_date': new_date, 'short_notice': short_notice, 'status': STATUS_RESCHEDULED,
    })
    # Re-derive ONLY due_at on the prep tasks — never their status. The prep
    # steps come from the car's flow (plan §4), not a hardcoded list.
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    flow = flows.get_flow(vehicle.get('destinatie') if vehicle else None)
    if flow is not None:
        prep_steps = [s[0] for s in flow['steps']]
        if flow.get('accessories_step'):
            prep_steps.append(flow['accessories_step'][0])
        for flow_step in prep_steps:
            task = _task_repo.get_by_flow_step(vehicle_id, flow_step)
            if task is not None:
                _task_repo.update_task(task['id'], {'due_at': new_date})

    _history_repo.record_history(
        vehicle_id, 'delivery_date_changed',
        {'delivery_date': str(old_date)},
        {'delivery_date': str(new_date), 'reason': reason},
        actor=actor, company_id=company_id,
    )
    _notify_dispo_logistics(company_id, 'Dată livrare modificată',
                            f'Noua dată de livrare: {new_date}.'
                            + (' Preaviz sub 2 zile.' if short_notice else ''))
    readiness.sync_predare(vehicle_id)
    return _request_repo.get_by_id(request['id']), ([_WARN_SHORT_NOTICE] if short_notice else [])


def convert_provisional_to_firm(vehicle_id: int) -> Optional[Dict[str, Any]]:
    """When the last CMR repair closes (Task 4), turn a provisional request
    firm and create the prep tasks. No-op when there's no provisional request
    or a repair is still open. Called from moves._finalize_repair."""
    request = _request_repo.get_active(vehicle_id)
    if request is None or not request.get('provisional'):
        return None
    if _damage_repo.has_open_cmr_repair(vehicle_id):
        return None

    _request_repo.update(request['id'], {'provisional': False})
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    has_accessories = bool(_accessory_repo.list_for_vehicle(vehicle_id))
    _create_prep_tasks(vehicle, request.get('delivery_date'), has_accessories=has_accessories)
    _history_repo.record_history(
        vehicle_id, 'delivery_request_firmed', {'provisional': True}, {'provisional': False},
        actor='system:repair-closed', company_id=request.get('company_id'),
    )
    readiness.sync_predare(vehicle_id)
    return _request_repo.get_by_id(request['id'])


def get_delivery_detail(vehicle_id: int) -> Dict[str, Any]:
    """Everything the Livrare tab needs (Task 11): the active delivery request
    (or None), the current readiness blockers, and the accessories list. Pure
    read."""
    evaluation = readiness.evaluate(vehicle_id)
    return {
        'request': _request_repo.get_active(vehicle_id),
        'ready': evaluation['ready'],
        'blockers': evaluation['blockers'],
        'accessories': _accessory_repo.list_for_vehicle(vehicle_id),
    }


def set_warranty(vehicle_id: int, warranty_start_date, actor: str) -> Dict[str, Any]:
    """Set the warranty start date on the active request (R12, Dispo-only —
    the route enforces the group). The plates date IS this date; there is no
    separate plates date field."""
    request = _request_repo.get_active(vehicle_id)
    if request is None:
        raise MoveError('no_active_delivery_request')
    _request_repo.update(request['id'], {'warranty_start_date': warranty_start_date})
    _history_repo.record_history(
        vehicle_id, 'warranty_set', {'warranty_start_date': str(request.get('warranty_start_date'))},
        {'warranty_start_date': str(warranty_start_date)},
        actor=actor, company_id=request.get('company_id'),
    )
    readiness.sync_predare(vehicle_id)
    return _request_repo.get_by_id(request['id'])


def link_documents(vehicle_id: int, fiscal_cert_document_id: Optional[int],
                   insurance_document_id: Optional[int], actor: str) -> Dict[str, Any]:
    """Link the fiscal certificate / insurance documents (uploaded as vehicle
    documents of type certificat_fiscal / asigurare) onto the active request
    (R12). Each id must be a document of the right type on THIS vehicle+company
    (else MoveError('invalid_document'))."""
    request = _request_repo.get_active(vehicle_id)
    if request is None:
        raise MoveError('no_active_delivery_request')
    company_id = request.get('company_id')

    patch: Dict[str, Any] = {}
    for doc_id, expected_type, field in (
        (fiscal_cert_document_id, _DOC_FISCAL, 'fiscal_cert_document_id'),
        (insurance_document_id, _DOC_INSURANCE, 'insurance_document_id'),
    ):
        if doc_id is None:
            continue
        doc = _doc_repo.get_by_id(doc_id)
        if (doc is None or doc.get('document_type') != expected_type
                or doc.get('vehicle_id') != vehicle_id or doc.get('company_id') != company_id):
            raise MoveError('invalid_document')
        patch[field] = doc_id

    if patch:
        _request_repo.update(request['id'], patch)
        _history_repo.record_history(
            vehicle_id, 'delivery_documents_linked', None, patch,
            actor=actor, company_id=company_id,
        )
        readiness.sync_predare(vehicle_id)
    return _request_repo.get_by_id(request['id'])


def add_accessories(vehicle_id: int, names: List[str], actor: str) -> List[Dict[str, Any]]:
    """Sales adds ordered accessories (R15). Dispo/Logistics/Service are
    notified. When the active request is firm and has no accessories_check
    task yet, one is created."""
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        raise ValueError(f'vehicle {vehicle_id} not found')
    company_id = vehicle.get('company_id')
    request = _request_repo.get_active(vehicle_id)

    created = []
    for name in names:
        if not name:
            continue
        created.append(_accessory_repo.create({
            'vehicle_id': vehicle_id, 'company_id': company_id,
            'request_id': request['id'] if request else None,
            'name': name, 'status': 'Comandat',
        }))

    flow = flows.get_flow(vehicle.get('destinatie'))
    accessories_step = flow.get('accessories_step') if flow else None
    if created and request and not request.get('provisional') and accessories_step:
        if _task_repo.get_by_flow_step(vehicle_id, FLOW_ACCESSORIES_CHECK) is None:
            step, assignee, action, _depends = accessories_step
            _task_repo.create_task({
                'vehicle_id': vehicle_id, 'company_id': company_id,
                'action': action, 'type': 'Programare',
                'flow_step': step, 'assignee': assignee,
                'due_at': request.get('delivery_date'),
            })

    if created:
        for group in ('Dispo', 'Logistică', 'Service'):
            notifications.notify_group(company_id, group, title='Listă accesorii comandate',
                                       message=f'{len(created)} accesorii de pregătit pentru livrare.')
        readiness.sync_predare(vehicle_id)
    return created


def set_accessory_status(accessory_id: int, status: str, eta, checked_by: Optional[int],
                         actor: str) -> Dict[str, Any]:
    """Logistics marks an accessory Comandat / Accesoriu nepregătit / În mașină.
    'Accesoriu nepregătit' notifies the sales advisor with the ETA (R15)."""
    accessory = _accessory_repo.get_by_id(accessory_id)
    if accessory is None:
        raise ValueError(f'accessory {accessory_id} not found')
    vehicle_id = accessory['vehicle_id']
    updated = _accessory_repo.set_status(accessory_id, status, checked_by=checked_by, eta=eta)

    if status == STATUS_NOT_READY:
        vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id) or {}
        if vehicle.get('sales_user_id'):
            notifications.notify_user(
                vehicle['sales_user_id'], 'Accesoriu nepregătit',
                message=f'Accesoriul „{accessory.get("name")}" nu este pregătit'
                        + (f' (ETA {eta}).' if eta else '.'),
            )
    readiness.sync_predare(vehicle_id)
    return updated
