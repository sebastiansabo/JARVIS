"""Tests for the Fișa mașinii aggregate (vehicle detail).

Layers:
  1. `build_core_detail` — logistics sections (identity + location/bay, history,
     tasks, checklist, îngrijire). Real DB.
  2. `build_vehicle_detail` — adds the CarPark `carpark` section matched by VIN
     (Task 2). Real DB.
  3. Route `GET /api/logistics/vehicles/<id>` — company-scoped 403/404 (Task 3).

Runs against localhost/defaultdb (conftest probe). Seeds under TEST_COMPANY_ID
(990002, cleaned by `logistics_cleanup`).

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb \
        venv/bin/python -m pytest tests/logistics/test_vehicle_detail.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.history_repository import HistoryRepository  # noqa: E402
from logistics.repositories.checklist_repository import ChecklistRepository  # noqa: E402
from logistics.repositories.location_repository import (  # noqa: E402
    LocationRepository,
    PositionRepository,
)
from logistics.services.vehicle_detail import build_core_detail  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402


def _seed_full_vehicle():
    """Seed a vehicle at a location/position with history, two tasks (one
    Îngrijire), and a checklist for its destination. Returns the vehicle id."""
    loc = LocationRepository().create_location(
        {'company_id': TEST_COMPANY_ID, 'name': 'Calea Turzii', 'code': 'CT'})
    pos = PositionRepository().create_position(
        {'company_id': TEST_COMPANY_ID, 'location_id': loc['id'], 'code': 'A-02'})
    veh = LogisticsVehicleRepository().create_vehicle({
        'order_ref': 'AW-FISA-1', 'model': 'Audi A4', 'vin': 'WAUZZZ8V1FA000001',
        'plate': 'B-123-ABC', 'destinatie': 'AAP',
        'location_id': loc['id'], 'position_id': pos['id'],
        'company_id': TEST_COMPANY_ID,
    })
    HistoryRepository().record_history(
        veh['id'], 'reception_confirmed', None, {'bay': 'A-02'},
        'intake:jarvis-alpha', company_id=TEST_COMPANY_ID)
    trepo = TaskRepository()
    trepo.create_task({
        'vehicle_id': veh['id'], 'action': 'Recepție programată', 'type': 'Recepție',
        'status': 'De făcut', 'assignee': 'Logistică', 'company_id': TEST_COMPANY_ID})
    trepo.create_task({
        'vehicle_id': veh['id'], 'action': 'Verificare baterie 12V', 'type': 'Îngrijire',
        'status': 'În lucru', 'assignee': 'Service', 'company_id': TEST_COMPANY_ID})
    ChecklistRepository().upsert_for_destinatie(
        TEST_COMPANY_ID, 'AAP', ['Inspecție PDI', 'Documente de livrare'])
    return veh['id']


def test_build_core_detail_assembles_all_logistics_sections(require_real_db, logistics_cleanup):
    vid = _seed_full_vehicle()
    detail = build_core_detail(vid)

    assert detail['vehicle']['order_ref'] == 'AW-FISA-1'
    assert detail['vehicle']['location_name'] == 'Calea Turzii'
    assert detail['vehicle']['position_code'] == 'A-02'
    assert len(detail['history']) >= 1
    assert len(detail['tasks']) == 2
    # care = only the Îngrijire task, not every task
    assert len(detail['care']) == 1
    assert detail['care'][0]['type'] == 'Îngrijire'
    assert detail['checklist']['destinatie'] == 'AAP'
    assert detail['checklist']['items'] == ['Inspecție PDI', 'Documente de livrare']


def test_build_core_detail_returns_none_for_missing_vehicle(require_real_db, logistics_cleanup):
    assert build_core_detail(999_000_111) is None
