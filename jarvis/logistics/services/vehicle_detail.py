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

    return {
        'vehicle': vehicle,
        'history': history,
        'tasks': tasks,
        'care': [t for t in tasks if t.get('type') == _CARE_TYPE],
        'checklist': checklist,
    }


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


def _checklist(company_id, destinatie) -> Optional[Dict[str, Any]]:
    if not company_id or not destinatie:
        return None
    row = ChecklistRepository().get(company_id, destinatie)
    if row is None:
        return None
    return {'destinatie': destinatie, 'items': row.get('items', [])}
