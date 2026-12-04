"""Per-car checklist completion (logistics_vehicles.checklist_done) + the
aggregate's derived checklist counts.

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_checklist_state.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.repositories.checklist_repository import ChecklistRepository  # noqa: E402
from logistics.services.vehicle_detail import build_core_detail  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402


def _vehicle(ref, destinatie):
    return LogisticsVehicleRepository().create_vehicle(
        {'order_ref': ref, 'model': 'A4', 'company_id': TEST_COMPANY_ID, 'destinatie': destinatie})


def test_set_checklist_item_toggles(require_real_db, logistics_cleanup):
    v = _vehicle('AW-CL-1', 'Intern')
    repo = LogisticsVehicleRepository()
    repo.set_checklist_item(v['id'], TEST_COMPANY_ID, 'Inspecție PDI', True)
    assert 'Inspecție PDI' in repo.get_vehicle_by_id(v['id'])['checklist_done']
    repo.set_checklist_item(v['id'], TEST_COMPANY_ID, 'Inspecție PDI', False)
    assert repo.get_vehicle_by_id(v['id'])['checklist_done'] == []


def test_aggregate_counts_against_template(require_real_db, logistics_cleanup):
    ChecklistRepository().upsert_for_destinatie(
        TEST_COMPANY_ID, 'Intern', [{'label': 'A', 'done': False}, {'label': 'B', 'done': False}])
    v = _vehicle('AW-CL-2', 'Intern')
    LogisticsVehicleRepository().set_checklist_item(v['id'], TEST_COMPANY_ID, 'A', True)
    d = build_core_detail(v['id'])
    assert d['checklist_total'] == 2
    assert d['checklist_remaining'] == 1
    assert d['checklist_complete'] is False
    assert d['checklist_done'] == ['A']


def test_aggregate_no_destinatie_is_complete(require_real_db, logistics_cleanup):
    d = build_core_detail(_vehicle('AW-CL-3', None)['id'])
    assert d['checklist_total'] == 0
    assert d['checklist_remaining'] == 0
    assert d['checklist_complete'] is True


def test_stale_ticked_label_does_not_break_remaining(require_real_db, logistics_cleanup):
    ChecklistRepository().upsert_for_destinatie(TEST_COMPANY_ID, 'Intern', [{'label': 'A', 'done': False}])
    v = _vehicle('AW-CL-4', 'Intern')
    LogisticsVehicleRepository().set_checklist_item(v['id'], TEST_COMPANY_ID, 'GONE', True)
    d = build_core_detail(v['id'])
    assert d['checklist_total'] == 1
    assert d['checklist_remaining'] == 1  # 'A' still open; 'GONE' not in template
