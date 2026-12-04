"""Flux 01 reception checks — the inspection checklist, the signed CMR, and
the damage branch layered onto the existing "Confirmă recepția" gate (R4/R5/
R6).

These validators run BEFORE any write (called from moves._build_patch, same
discipline as the bay guard), each raising MoveError(code) so routes map them
to 400 {error: code}. No SQL here — all DB access goes through the Task 1
repositories, per the module boundary. MoveError and _is_positive_int live in
moves.py; this module is imported lazily from there (inside the reception
branch), so the top-level import below never forms a cycle: by the time a
reception is confirmed, moves has fully initialised.
"""
from typing import Any, Dict, Optional, Tuple

from logistics.repositories.damage_repository import DAMAGE_SOURCE_CMR, DamageRepository
from logistics.repositories.document_repository import LogisticsDocumentRepository
from logistics.repositories.history_repository import HistoryRepository
from logistics.repositories.photo_repository import PhotoRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services.moves import MoveError, _is_positive_int
from logistics.services.rules import (
    _ASSOCIATION_CLARIFICARE,
    _ETAPA_IN_TRANZIT,
    _RECEPTIE_ACTION,
    _RECEPTIE_TASK_TYPE,
    _VIN_PLACEHOLDER_PREFIX,
)

CMR_DOCUMENT_TYPE = 'cmr'
CONDITION_WITH_DAMAGE = 'Cu daună'
# A CMR damage needs an overview + a detail photo before the car may be
# received 'Cu daună' (R5).
MIN_CMR_DAMAGE_PHOTOS = 2
_HISTORY_RECEPTION_UNMATCHED = 'reception_unmatched'


def validate_cmr(reception: Dict[str, Any], task: Dict[str, Any]) -> int:
    """The reception must carry a signed CMR document (R5). `cmr_document_id`
    must be a positive int pointing to a `cmr`-type document on THIS vehicle
    and company — otherwise MoveError('reception_requires_cmr'). Returns the
    validated id."""
    cmr_document_id = reception.get('cmr_document_id')
    if not _is_positive_int(cmr_document_id):
        raise MoveError('reception_requires_cmr')
    doc = LogisticsDocumentRepository().get_by_id(cmr_document_id)
    if (doc is None
            or doc.get('document_type') != CMR_DOCUMENT_TYPE
            or doc.get('vehicle_id') != task.get('vehicle_id')
            or doc.get('company_id') != task.get('company_id')):
        raise MoveError('reception_requires_cmr')
    return cmr_document_id


def validate_checklist(reception: Dict[str, Any]) -> list:
    """The inspection checklist (populated from the destinatie template) must
    be a non-empty list with every item ticked (R4) — otherwise
    MoveError('reception_checklist_incomplete'). Returns the checklist."""
    checklist = reception.get('checklist')
    if not isinstance(checklist, list) or not checklist:
        raise MoveError('reception_checklist_incomplete')
    for item in checklist:
        if not isinstance(item, dict) or not item.get('done'):
            raise MoveError('reception_checklist_incomplete')
    return checklist


def has_damage(reception: Dict[str, Any]) -> bool:
    """A reception is 'with damage' when the dialog's toggle is set or the
    condition is explicitly 'Cu daună'."""
    return bool(reception.get('has_damage')) or reception.get('condition') == CONDITION_WITH_DAMAGE


def validate_damage(reception: Dict[str, Any], task: Dict[str, Any]) -> bool:
    """When the reception is with damage, there must be at least one CMR-sourced
    damage record carrying at least two photos (overview + detail, R5) —
    otherwise MoveError('reception_damage_incomplete'). Returns whether the
    reception has damage (False means no further damage handling)."""
    if not has_damage(reception):
        return False

    vehicle_id = task.get('vehicle_id')
    cmr_damage_ids = {
        d['id'] for d in DamageRepository().list_by_vehicle(vehicle_id)
        if d.get('source') == DAMAGE_SOURCE_CMR
    }
    if not cmr_damage_ids:
        raise MoveError('reception_damage_incomplete')

    photo_counts: Dict[int, int] = {}
    for photo in PhotoRepository().list_by_vehicle(vehicle_id):
        damage_id = photo.get('damage_id')
        if damage_id in cmr_damage_ids:
            photo_counts[damage_id] = photo_counts.get(damage_id, 0) + 1

    if not any(count >= MIN_CMR_DAMAGE_PHOTOS for count in photo_counts.values()):
        raise MoveError('reception_damage_incomplete')
    return True


def create_unmatched_reception(vin: str, cmr_document: Optional[str], note: Optional[str],
                               company_id: int, actor: str) -> Tuple[Dict[str, Any], Dict[str, Any], bool]:
    """Receive a car whose VIN is not (yet) in the Dispo feed (R2). Creates a
    vehicle under the placeholder order_ref 'VIN:<vin>' with
    association_status 'În clarificare', plus an open Recepție task, and a
    `reception_unmatched` history row — all in one transaction. A later feed
    event for the same VIN resolves this row (rules.handle_transport_in_
    derulare flips it to 'Asociat' and replaces the placeholder order_ref),
    never a second vehicle.

    Idempotent: if a vehicle already exists for this VIN in the company, that
    vehicle (and its open Recepție task) is returned unchanged. Returns
    (vehicle, task, created)."""
    vehicle_repo = LogisticsVehicleRepository()
    task_repo = TaskRepository()
    history_repo = HistoryRepository()

    existing = vehicle_repo.get_vehicle_by_vin(vin, company_id)
    if existing is not None:
        return existing, task_repo.get_open_reception_task(existing['id']), False

    vehicle_data = {
        'order_ref': f'{_VIN_PLACEHOLDER_PREFIX}{vin}',
        'vin': vin,
        'etapa_parc': _ETAPA_IN_TRANZIT,
        'association_status': _ASSOCIATION_CLARIFICARE,
        'company_id': company_id,
    }

    def _work(cursor):
        vehicle = vehicle_repo.create_vehicle(vehicle_data, cursor=cursor)
        task = task_repo.create_task({
            'vehicle_id': vehicle['id'],
            'action': _RECEPTIE_ACTION,
            'type': _RECEPTIE_TASK_TYPE,
            'company_id': company_id,
        }, cursor=cursor)
        history_repo.record_history(
            vehicle['id'], _HISTORY_RECEPTION_UNMATCHED, None,
            {'vin': vin, 'cmr_document': cmr_document, 'note': note,
             'association_status': _ASSOCIATION_CLARIFICARE},
            actor=actor, company_id=company_id, cursor=cursor,
        )
        return vehicle, task

    vehicle, task = vehicle_repo.execute_many(_work)
    return vehicle, task, True
