"""Fișa mașinii aggregator — assembles a single vehicle's detail payload.

`build_core_detail` gathers the logistics-owned sections (identity + resolved
location/bay, history timeline, tasks, îngrijire/care tasks, destination
checklist). `build_vehicle_detail` (Task 2) wraps it with the read-only CarPark
`carpark` section matched by VIN.

Every read repo is tenant-agnostic here: the caller (the route) is responsible
for the company-scope guard before returning this payload.
"""
import logging
from typing import Any, Dict, Optional

from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.history_repository import HistoryRepository
from logistics.repositories.checklist_repository import ChecklistRepository
from logistics.repositories.location_repository import (
    LocationRepository,
    PositionRepository,
)
from logistics.repositories.cost_repository import LogisticsCostRepository
from logistics.repositories.document_repository import LogisticsDocumentRepository
from logistics.repositories.photo_repository import PhotoRepository
from logistics.repositories.damage_repository import DamageRepository

logger = logging.getLogger(__name__)

_CARE_TYPE = 'Îngrijire'


def build_core_detail(vehicle_id: int) -> Optional[Dict[str, Any]]:
    """Assemble the logistics sections of a vehicle's Fișa.

    Returns None when the vehicle doesn't exist. The returned `vehicle` dict is
    the raw row plus resolved `location_name` / `position_code` (None when the
    vehicle has no location/position). `care` is the subset of `tasks` of type
    Îngrijire. `checklist` is the destination's shared template ({destinatie,
    items}) or None when none is configured.
    """
    vehicle = LogisticsVehicleRepository().get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        return None

    vehicle = dict(vehicle)
    vehicle['location_name'] = _location_name(vehicle.get('location_id'))
    vehicle['position_code'] = _position_code(vehicle.get('position_id'))

    tasks = TaskRepository().list_tasks({'vehicle_id': vehicle_id})
    history = HistoryRepository().list_history_for_vehicle(vehicle_id)
    checklist = _checklist(vehicle.get('company_id'), vehicle.get('destinatie'))

    # Per-car checklist readiness: how many of the destination template's items
    # this car has ticked. Template items are strings OR {label} dicts; unknown
    # ticked labels (stale after a template edit) don't count toward progress.
    done_labels = set(vehicle.get('checklist_done') or [])
    template_labels = [_item_label(i) for i in (checklist['items'] if checklist else [])]
    template_labels = [l for l in template_labels if l]
    checklist_total = len(template_labels)
    checklist_remaining = sum(1 for l in template_labels if l not in done_labels)

    return {
        'vehicle': vehicle,
        'history': history,
        'tasks': tasks,
        'care': [t for t in tasks if t.get('type') == _CARE_TYPE],
        'checklist': checklist,
        'checklist_done': sorted(done_labels),
        'checklist_total': checklist_total,
        'checklist_remaining': checklist_remaining,
        'checklist_complete': checklist_remaining == 0,
        'logistics_costs': LogisticsCostRepository().list_by_vehicle(vehicle_id),
        'logistics_documents': LogisticsDocumentRepository().list_by_vehicle(vehicle_id),
        'logistics_photos': PhotoRepository().list_by_vehicle(vehicle_id),
        'logistics_damages': DamageRepository().list_by_vehicle(vehicle_id),
    }


def build_vehicle_detail(vehicle_id: int) -> Optional[Dict[str, Any]]:
    """Full Fișa: the core logistics sections plus a read-only `carpark`
    section (Costuri + Documente) matched by exact VIN across any company.

    Returns None when the vehicle doesn't exist. The CarPark section degrades to
    `{matched: False, ...}` on a missing/blank VIN, no CarPark match, or any
    CarPark/Spaces read error — never raising out of the whole Fișa.
    """
    detail = build_core_detail(vehicle_id)
    if detail is None:
        return None
    # Presign the logistics-own documents (http(s)/data links pass through
    # unchanged; our own Spaces keys get signed). Only ever sign an external link
    # or a key under this module's prefix — never an arbitrary key, so a stray
    # value can't be turned into a readable URL for someone else's object.
    for doc in detail['logistics_documents']:
        url = doc.get('file_url')
        if url and (url.startswith(('http://', 'https://', 'data:')) or url.startswith('logistics/')):
            doc['file_url'] = _presign(url)
    for photo in detail['logistics_photos']:
        url = photo.get('url')
        if url and (url.startswith(('http://', 'https://', 'data:')) or url.startswith('logistics/')):
            photo['url'] = _presign(url)
    for damage in detail['logistics_damages']:
        url = damage.get('photo_url')
        if url and (url.startswith(('http://', 'https://', 'data:')) or url.startswith('logistics/')):
            damage['photo_url'] = _presign(url)
    detail['carpark'] = _carpark_section(detail['vehicle'].get('vin'))
    return detail


def _carpark_section(vin) -> Dict[str, Any]:
    """CarPark cost lines + documents for the car whose VIN matches `vin`.

    Match is exact on a non-empty VIN, across any company (owner-approved — the
    group treats the car as one asset). Document `file_url`s are presigned.
    """
    empty = {'matched': False, 'vin': vin, 'costs': [], 'documents': []}
    if not vin:
        return empty
    try:
        # Imported lazily to avoid import-time coupling to CarPark.
        from carpark.repositories.vehicle_repository import VehicleRepository
        from carpark.repositories.cost_line_repository import CostLineRepository
        from carpark.repositories.document_repository import DocumentRepository

        cp_vehicle = VehicleRepository().get_by_vin(vin)
        if cp_vehicle is None:
            return empty

        cost_repo = CostLineRepository()
        costs = cost_repo.get_lines_by_vehicle(cp_vehicle['id'])
        for line in costs:
            line['costs'] = cost_repo.get_costs_by_line(line['id'])

        documents = DocumentRepository().list_for_vehicle(cp_vehicle['id'])
        for doc in documents:
            if doc.get('file_url'):
                doc['file_url'] = _presign(doc['file_url'])

        return {
            'matched': True,
            'vin': vin,
            'carpark_vehicle_id': cp_vehicle['id'],
            'costs': costs,
            'documents': documents,
        }
    except Exception as e:
        logger.warning('Fișa CarPark section failed for vin=%r: %s', vin, e)
        return empty


def _presign(ref: str) -> str:
    """Presign a stored ref into a fetchable URL (http(s)/data refs pass through
    unchanged). Resilient: a Spaces/presign failure returns the raw ref rather
    than crashing the whole Fișa (a broken link beats a 500). Isolated so tests
    can stub the Spaces boundary."""
    try:
        from carpark.services.photo_urls import public_photo_url
        return public_photo_url(ref)
    except Exception:
        logger.warning('Presign failed for %r', ref, exc_info=True)
        return ref


def _location_name(location_id) -> Optional[str]:
    if not location_id:
        return None
    row = LocationRepository().get_location_by_id(location_id)
    return row['name'] if row else None


def _position_code(position_id) -> Optional[str]:
    if not position_id:
        return None
    row = PositionRepository().get_position_by_id(position_id)
    return row['code'] if row else None


def _item_label(item) -> Optional[str]:
    """A checklist item is either a plain label string or a {label, done} dict."""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        return item.get('label')
    return None


def _checklist(company_id, destinatie) -> Optional[Dict[str, Any]]:
    if not company_id or not destinatie:
        return None
    row = ChecklistRepository().get(company_id, destinatie)
    if row is None:
        return None
    return {'destinatie': destinatie, 'items': row.get('items', [])}
