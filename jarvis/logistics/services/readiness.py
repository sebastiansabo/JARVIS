"""Readiness — the ONE place that decides whether a car may be marked
`Pregătit de predare` (R9, R17). Every path that sets ready goes through
`mark_ready`, which re-evaluates first; nothing else may set that status
(Task 9 locks the other writers).

- `evaluate(vehicle_id)` is a PURE read: it returns the open blockers and
  whether the car is ready. No writes, no side effects.
- `mark_ready(...)` re-evaluates and either rejects with the blocker list or
  flips `predare` + moves the car + notifies sales, atomically.
- `sync_predare(...)` keeps `predare` in step with the blockers between a
  request existing and the ready gate — called after every delivery write
  (Tasks 4/7/8). It never sets `Pregătit de predare` (only mark_ready does)
  nor `Predat`.

No SQL here — all DB access through the Task 1/6 repositories.
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from logistics import flows
from logistics.flow_steps import (
    BLOCKER_ACCESORIU, BLOCKER_COSMETICA, BLOCKER_FARA_SOLICITARE, BLOCKER_FLUX_NEDEFINIT,
    BLOCKER_NUMERE, BLOCKER_REPARATIE, BLOCKER_TEHNIC, FLOW_COSMETIC, FLOW_PLATES, FLOW_TECH_CHECK,
)
from logistics.repositories.accessory_repository import AccessoryRepository
from logistics.repositories.damage_repository import DamageRepository
from logistics.repositories.delivery_request_repository import DeliveryRequestRepository
from logistics.repositories.dispo_status_repository import DispoStatusRepository
from logistics.repositories.history_repository import HistoryRepository
from logistics.repositories.location_repository import PositionRepository
from logistics.repositories.outbound_event_repository import OutboundEventRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services import notifications
from logistics.services.moves import MoveError, _is_positive_int

_FINALIZAT = 'Finalizat'
_PREDARE_READY = 'Pregătit de predare'
_PREDARE_WAITING = 'În așteptare'
_PREDARE_BLOCKED = 'Blocat'
_PREDARE_DELIVERED = 'Predat'
_HISTORY_READY = 'ready_for_handover'
_HISTORY_PREDARE_SYNCED = 'predare_synced'
_HISTORY_DELIVERED = 'delivered_to_client'
# The outbound event CODE is a literal (like reception's 'Livrat dealer'); the
# Dispo-table STATUS string it reports is configurable (role 'livrat_client').
_OUTBOUND_LIVRAT_CLIENT = 'Livrat client'

# kind -> (label, owner group). Labels Romanian with diacritics; mirrored in
# the frontend blockers panel (Task 11).
_BLOCKER_META = {
    BLOCKER_REPARATIE: ('Reparație daună CMR deschisă', 'Service'),
    BLOCKER_TEHNIC: ('Verificarea tehnică nu a trecut', 'Service'),
    BLOCKER_COSMETICA: ('Cosmetica nu este finalizată', 'Logistică'),
    BLOCKER_NUMERE: ('Numerele nu sunt pregătite', 'Logistică'),
    BLOCKER_ACCESORIU: ('Accesoriu nepregătit', 'Logistică'),
    BLOCKER_FARA_SOLICITARE: ('Nu există o solicitare de livrare', 'Vânzări'),
    BLOCKER_FLUX_NEDEFINIT: ('Flux nedefinit pentru această destinație', 'Logistică'),
}


def _blocker(kind: str, eta=None, since=None) -> Dict[str, Any]:
    label, owner = _BLOCKER_META[kind]
    return {'kind': kind, 'label': label, 'owner': owner, 'eta': eta, 'since': since}


def evaluate(vehicle_id: int) -> Dict[str, Any]:
    """Return {ready: bool, blockers: [{kind, label, owner, eta, since}]} for a
    vehicle. Pure read — no writes. A car is ready only when the list is empty:
    no open CMR repair, a delivery request exists, the technical check /
    cosmetics / plates steps are all Finalizat, and every ordered accessory is
    in the car."""
    blockers: List[Dict[str, Any]] = []

    # `reparatie` is implicit for EVERY flow — a CMR repair always blocks.
    if DamageRepository().has_open_cmr_repair(vehicle_id):
        blockers.append(_blocker(BLOCKER_REPARATIE))

    # The car's destination decides the flow (plan §4). No entry → can never be
    # ready (flux_nedefinit); only the blocker kinds the flow declares are
    # evaluated — no Flux 01 step list lives here.
    vehicle = LogisticsVehicleRepository().get_vehicle_by_id(vehicle_id)
    flow = flows.get_flow(vehicle.get('destinatie') if vehicle else None)
    if flow is None:
        blockers.append(_blocker(BLOCKER_FLUX_NEDEFINIT))
        return {'ready': len(blockers) == 0, 'blockers': blockers}

    kinds = flow['blocker_kinds']
    if BLOCKER_FARA_SOLICITARE in kinds and flow.get('needs_delivery_request'):
        if DeliveryRequestRepository().get_active(vehicle_id) is None:
            blockers.append(_blocker(BLOCKER_FARA_SOLICITARE))
            return {'ready': len(blockers) == 0, 'blockers': blockers}

    task_repo = TaskRepository()
    for kind, step in (
        (BLOCKER_TEHNIC, FLOW_TECH_CHECK),
        (BLOCKER_COSMETICA, FLOW_COSMETIC),
        (BLOCKER_NUMERE, FLOW_PLATES),
    ):
        if kind not in kinds:
            continue
        task = task_repo.get_by_flow_step(vehicle_id, step)
        if task is not None and task.get('status') != _FINALIZAT:
            blockers.append(_blocker(kind, eta=task.get('eta'), since=task.get('created_at')))

    if BLOCKER_ACCESORIU in kinds and AccessoryRepository().count_not_in_car(vehicle_id) > 0:
        blockers.append(_blocker(BLOCKER_ACCESORIU))

    return {'ready': len(blockers) == 0, 'blockers': blockers}


def _validate_delivery_position(vehicle: Dict[str, Any], position_id: int) -> int:
    """Tenant + integrity guard for the delivery-area position mark_ready moves
    the car to (same class as moves._require_valid_bay): a positive id whose
    position row belongs to the vehicle's own company. Returns the position's
    location_id. Raises MoveError('ready_invalid_position') otherwise."""
    if not _is_positive_int(position_id):
        raise MoveError('ready_invalid_position')
    position = PositionRepository().get_position_by_id(position_id)
    if position is None or position.get('company_id') != vehicle.get('company_id'):
        raise MoveError('ready_invalid_position')
    return position.get('location_id')


def mark_ready(vehicle_id: int, actor: str, position_id: int) -> Dict[str, Any]:
    """Re-evaluate and, only if there are no blockers, flip the car to
    `Pregătit de predare`, move it to the given delivery-area position, record
    `ready_for_handover`, and notify the sales advisor — all atomically.
    Raises MoveError('not_ready', {'blockers': [...]}) when any blocker is
    open."""
    vehicle = LogisticsVehicleRepository().get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        raise ValueError(f'vehicle {vehicle_id} not found')

    result = evaluate(vehicle_id)
    if result['blockers']:
        raise MoveError('not_ready', {'blockers': result['blockers']})

    location_id = _validate_delivery_position(vehicle, position_id)
    company_id = vehicle.get('company_id')

    vehicle_repo = LogisticsVehicleRepository()
    history_repo = HistoryRepository()

    def _work(cursor):
        updated = vehicle_repo.update_vehicle(
            vehicle_id,
            {'predare': _PREDARE_READY, 'location_id': location_id, 'position_id': position_id},
            cursor=cursor, allow_ready_predare=True,
        )
        history_repo.record_history(
            vehicle_id, _HISTORY_READY, {'predare': vehicle.get('predare')},
            {'predare': _PREDARE_READY, 'position_id': position_id},
            actor=actor, company_id=company_id, cursor=cursor,
        )
        return updated

    updated = vehicle_repo.execute_many(_work)

    if vehicle.get('sales_user_id'):
        notifications.notify_user(
            vehicle['sales_user_id'], 'Mașină pregătită de predare',
            message=f'Mașina {vehicle.get("order_ref") or vehicle.get("vin") or ""} '
                    f'este pregătită de predare.',
        )
    return updated


def mark_delivered(vehicle_id: int, actor: str) -> Dict[str, Any]:
    """Flip a car from `Pregătit de predare` to `Predat` (handed to the
    client) and enqueue a `Livrat client` outbound event for jarvis-alpha to
    pull — the Predat terminus of the stage board, mirroring reception's
    `Livrat dealer`. The event CODE is a literal; `payload.dispo_status` is the
    status an admin mapped to role `livrat_client` (null when none is), so no
    Dispo status string is hardcoded (Phase-1 invariant). All atomic.

    Raises MoveError('not_ready_for_delivery') unless the car is currently
    `Pregătit de predare` — only a ready car can be delivered, and the guard
    makes a repeat call a no-op error rather than a second outbound event."""
    vehicle_repo = LogisticsVehicleRepository()
    vehicle = vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        raise ValueError(f'vehicle {vehicle_id} not found')
    if vehicle.get('predare') != _PREDARE_READY:
        raise MoveError('not_ready_for_delivery')

    company_id = vehicle.get('company_id')
    # Resolved BEFORE the transaction opens (like _confirm_reception's
    # livrat_dealer status), null when no status is mapped to the role.
    dispo_status = DispoStatusRepository().get_status_for_role(company_id, 'livrat_client')
    delivered_at_iso = datetime.now(timezone.utc).isoformat()
    history_repo = HistoryRepository()

    def _work(cursor):
        updated = vehicle_repo.update_vehicle(
            vehicle_id, {'predare': _PREDARE_DELIVERED}, cursor=cursor,
        )
        history_repo.record_history(
            vehicle_id, _HISTORY_DELIVERED, {'predare': _PREDARE_READY},
            {'predare': _PREDARE_DELIVERED}, actor=actor, company_id=company_id, cursor=cursor,
        )
        OutboundEventRepository().enqueue(
            company_id, vehicle.get('order_ref'), vehicle.get('vin'),
            _OUTBOUND_LIVRAT_CLIENT,
            {'vin': vehicle.get('vin'), 'order_ref': vehicle.get('order_ref'),
             'delivered_at': delivered_at_iso, 'dispo_status': dispo_status},
            cursor=cursor,
        )
        return updated

    return vehicle_repo.execute_many(_work)


def sync_predare(vehicle_id: int) -> Optional[Dict[str, Any]]:
    """Keep `predare` in step with the open blockers (called after every
    delivery write — Tasks 4/7/8). Sets `Blocat` when a delivery request exists
    and a blocker is open, `În așteptare` otherwise. NEVER sets
    `Pregătit de predare` (only mark_ready does) or `Predat`; a ready car with
    no blockers is left ready, a delivered car is left delivered."""
    vehicle_repo = LogisticsVehicleRepository()
    vehicle = vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None or vehicle.get('predare') == _PREDARE_DELIVERED:
        return vehicle

    current = vehicle.get('predare')
    blockers_open = bool(evaluate(vehicle_id)['blockers'])
    if current == _PREDARE_READY and not blockers_open:
        return vehicle  # still ready — don't downgrade

    has_request = DeliveryRequestRepository().get_active(vehicle_id) is not None
    new_status = _PREDARE_BLOCKED if (has_request and blockers_open) else _PREDARE_WAITING
    if new_status == current:
        return vehicle

    history_repo = HistoryRepository()

    def _work(cursor):
        updated = vehicle_repo.update_vehicle(vehicle_id, {'predare': new_status}, cursor=cursor)
        history_repo.record_history(
            vehicle_id, _HISTORY_PREDARE_SYNCED, {'predare': current}, {'predare': new_status},
            actor='system:readiness', company_id=vehicle.get('company_id'), cursor=cursor,
        )
        return updated

    return vehicle_repo.execute_many(_work)
