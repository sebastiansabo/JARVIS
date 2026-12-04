"""Task 5c — the `Status Dispo` configurable intake rule.

`handle_status_dispo` resolves `payload['status']` to a role via the
logistics_dispo_status_map and delegates: `intrare_flux` creates a vehicle +
Recepție task (and a repeat with a changed ETA moves the task's due_at like
`ETA actualizat`); `stoc_curtici` mirrors a Curtici-stock row (no vehicle);
an unmapped status is ignored but still logged (raw status captured).

Driven through the real apply_event() pipeline, DB-backed via the shared
logistics conftest; seeds under company_id=990002.
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402

from logistics.repositories.dispo_status_repository import DispoStatusRepository  # noqa: E402
from logistics.repositories.dispo_stock_repository import DispoStockRepository  # noqa: E402
from logistics.repositories.intake_event_repository import IntakeEventRepository  # noqa: E402
from logistics.repositories.task_repository import TaskRepository  # noqa: E402
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository  # noqa: E402
from logistics.services.intake import apply_event  # noqa: E402

from .conftest import TEST_COMPANY_ID  # noqa: E402

_status_repo = DispoStatusRepository()
_vehicle_repo = LogisticsVehicleRepository()
_task_repo = TaskRepository()
_stock_repo = DispoStockRepository()
_event_repo = IntakeEventRepository()

_TRANZIT = 'În tranzit către dealer'
_CURTICI = 'Intrare Curtici'


def _event(order_ref, status, ts, **payload):
    return apply_event({
        'order_ref': order_ref, 'code': 'Status Dispo', 'event_ts': ts,
        'payload': {'company_id': TEST_COMPANY_ID, 'status': status, **payload},
    })


def _map_defaults():
    _status_repo.set_role_statuses(TEST_COMPANY_ID, 'intrare_flux', [_TRANZIT])
    _status_repo.set_role_statuses(TEST_COMPANY_ID, 'stoc_curtici', [_CURTICI])


def test_intrare_flux_status_creates_vehicle_and_reception(require_real_db, logistics_cleanup):
    _map_defaults()
    out = _event('AW-SD-01', _TRANZIT, 1000, destinatie='Intern', eta='2026-12-20')
    assert out['result'] == 'created'
    v = _vehicle_repo.get_vehicle_by_id(out['vehicle_id'])
    assert v['etapa_parc'] == 'În tranzit'
    task = _task_repo.get_open_reception_task(v['id'])
    assert task is not None


def test_intrare_flux_repeat_with_new_eta_behaves_as_eta_update(require_real_db, logistics_cleanup):
    _map_defaults()
    created = _event('AW-SD-02', _TRANZIT, 1000, eta='2026-12-20')
    vid = created['vehicle_id']
    first_task = _task_repo.get_open_reception_task(vid)

    out = _event('AW-SD-02', _TRANZIT, 1001, eta='2026-12-28')
    assert out['result'] == 'updated'
    assert out['vehicle_id'] == vid
    # Same card, moved due_at — never a second Recepție task.
    task = _task_repo.get_open_reception_task(vid)
    assert task['id'] == first_task['id']
    assert str(task['due_at']).startswith('2026-12-28')


def test_stoc_curtici_status_mirrors_stock_no_vehicle(require_real_db, logistics_cleanup):
    _map_defaults()
    out = _event('AW-SD-03', _CURTICI, 1000, vin='WVW-SD-03', model='Golf')
    assert out['result'] == 'updated'
    assert _stock_repo.get_by_vin(TEST_COMPANY_ID, 'WVW-SD-03') is not None
    assert _vehicle_repo.get_vehicle_by_vin('WVW-SD-03', TEST_COMPANY_ID) is None


def test_unmapped_status_is_ignored_but_logged(require_real_db, logistics_cleanup):
    _map_defaults()
    out = _event('AW-SD-04', 'Status Necunoscut', 1000)
    assert out['result'] == 'ignored'
    assert _vehicle_repo.get_vehicle_by_order_ref('AW-SD-04') is None
    # Logged with the raw status captured in the payload (Sincronizare shows it).
    events = _event_repo.list_recent(TEST_COMPANY_ID, 50)
    logged = [e for e in events if e.get('order_ref') == 'AW-SD-04']
    assert logged and logged[0]['payload'].get('status') == 'Status Necunoscut'


def test_status_dispo_with_no_map_configured_is_ignored(require_real_db, logistics_cleanup):
    # No status map at all → every Status Dispo event is ignored (defaults are
    # NOT pre-selected; until an admin maps a trigger, nothing enters).
    out = _event('AW-SD-05', _TRANZIT, 1000)
    assert out['result'] == 'ignored'
    assert _vehicle_repo.get_vehicle_by_order_ref('AW-SD-05') is None
