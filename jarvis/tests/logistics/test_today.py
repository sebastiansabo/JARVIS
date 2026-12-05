"""Azi dashboard aggregate — Task 3 of the workspace plan (home-page stat
cards + agenda + situația parcului).

Tests `DashboardRepository.today(company_id, today_date)` DIRECTLY against
the real DB (same pattern as test_board.py) — the route in
jarvis/logistics/routes/dashboard.py is a thin `@login_required` wrapper
with no SQL of its own; this suite is the actual query-logic coverage.

Runs against localhost/defaultdb via the probe in conftest.py; seeds under
the sentinel `company_id=990002` (TEST_COMPANY_ID) and relies on
`logistics_cleanup` to delete those rows before/after each test. The
cross-company test additionally seeds+cleans up the shared second-tenant
sentinel `990003` (same convention as test_setari_schema.py's
OTHER_COMPANY_ID) — logistics_vehicles cascades to logistics_tasks, so one
DELETE on logistics_vehicles is enough.

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest jarvis/tests/logistics/test_today.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest

from logistics.repositories.dashboard_repository import DashboardRepository
from logistics.repositories.damage_repository import DamageRepository
from logistics.repositories.delivery_request_repository import DeliveryRequestRepository
from logistics.repositories.task_repository import TaskRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository

from .conftest import TEST_COMPANY_ID, get_cursor, get_db, release_db

OTHER_COMPANY_ID = 990003  # a second tenant, used only to prove company-scoping

TODAY = date.today()
YESTERDAY = TODAY - timedelta(days=1)


def _at(d, hour=9):
    return datetime.combine(d, time(hour, 0))


@pytest.fixture
def other_company_cleanup():
    """Delete the second-tenant sentinel's vehicle rows (cascades to its
    tasks) before and after the test."""

    def _delete():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_vehicles WHERE company_id = %s', (OTHER_COMPANY_ID,))
            conn.commit()
        finally:
            release_db(conn)

    _delete()
    yield
    _delete()


def test_today_snapshot_counts_and_breakdown(require_real_db, logistics_cleanup):
    vrepo = LogisticsVehicleRepository()
    trepo = TaskRepository()
    drepo = DashboardRepository()

    vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-8001', 'model': 'Skoda Octavia',
        'etapa_parc': 'În stoc', 'company_id': TEST_COMPANY_ID,
    })

    due_today = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Verificare la recepție',
        'type': 'Recepție', 'status': 'De făcut', 'assignee': 'Logistică',
        'due_at': _at(TODAY, 9), 'company_id': TEST_COMPANY_ID,
    })
    programare_today = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Programare RAR',
        'type': 'Programare', 'status': 'De făcut', 'assignee': 'Logistică',
        'due_at': _at(TODAY, 14), 'company_id': TEST_COMPANY_ID,
    })
    blocat = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Solicită certificatul de conformitate',
        'type': 'Documente', 'status': 'Blocat', 'assignee': 'Vânzări',
        'due_at': _at(YESTERDAY), 'block_reason': 'Lipsă document',
        'block_next_action': 'Contact furnizor', 'company_id': TEST_COMPANY_ID,
    })
    in_lucru = trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Verificare baterie 12V',
        'type': 'Îngrijire', 'status': 'În lucru', 'assignee': 'Service',
        'company_id': TEST_COMPANY_ID,  # no due_at -- must not break the today-filter
    })
    trepo.create_task({
        'vehicle_id': vehicle['id'], 'action': 'Predare client',
        'type': 'Predare', 'status': 'Finalizat', 'assignee': 'Vânzări',
        'due_at': _at(YESTERDAY), 'company_id': TEST_COMPANY_ID,
    })

    snapshot = drepo.today(TEST_COMPANY_ID, TODAY)

    # Today-filter: only the two tasks actually due today -- not yesterday's
    # Blocat/Finalizat cards, and not the due_at-less În lucru card.
    assert {t['id'] for t in snapshot['activitati_azi']} == {due_today['id'], programare_today['id']}
    assert snapshot['agenda'] == snapshot['activitati_azi']
    # Ordered by due_at ascending (09:00 before 14:00).
    assert [t['id'] for t in snapshot['agenda']] == [due_today['id'], programare_today['id']]

    assert snapshot['masini_in_custodie'] == 1
    assert snapshot['programari_azi'] == 1
    assert snapshot['blocaje'] == 1
    assert blocat['status'] == 'Blocat'  # sanity on the seeded fixture itself

    assert snapshot['situatia_parcului'] == {'În stoc': 1}

    assert snapshot['activitate_in_lucru'] is not None
    assert snapshot['activitate_in_lucru']['id'] == in_lucru['id']
    assert snapshot['activitate_in_lucru']['title'] == 'Verificare baterie 12V'
    assert snapshot['activitate_in_lucru']['vehicle_model'] == 'Skoda Octavia'


def _set_predare(vehicle_id, predare):
    conn = get_db()
    try:
        cur = get_cursor(conn)
        cur.execute('UPDATE logistics_vehicles SET predare = %s WHERE id = %s', (predare, vehicle_id))
        conn.commit()
    finally:
        release_db(conn)


def test_today_flux_counts(require_real_db, logistics_cleanup):
    """Task 12 — the Azi 'flux' counts: receptions in clarification, open CMR
    repairs, short-notice requests, and near-term (≤2-day) deliveries that are
    still blocked."""
    vrepo = LogisticsVehicleRepository()
    drepo = DashboardRepository()
    rrepo = DeliveryRequestRepository()

    # A reception still in clarification (not yet delivered).
    vrepo.create_vehicle({'order_ref': 'AW-FX-CLAR', 'model': 'A4', 'company_id': TEST_COMPANY_ID,
                          'etapa_parc': 'În pregătire', 'association_status': 'În clarificare'})
    # An open CMR repair.
    rep = vrepo.create_vehicle({'order_ref': 'AW-FX-REP', 'model': 'A4', 'company_id': TEST_COMPANY_ID,
                                'etapa_parc': 'În pregătire'})
    DamageRepository().create({'vehicle_id': rep['id'], 'company_id': TEST_COMPANY_ID,
                               'zone': 'x', 'source': 'Daună CMR', 'repair_status': 'Deschisă'})
    # A short-notice request (delivery far out — only the short_notice flag matters here).
    sn = vrepo.create_vehicle({'order_ref': 'AW-FX-SN', 'model': 'A4', 'company_id': TEST_COMPANY_ID,
                               'etapa_parc': 'În pregătire'})
    rrepo.create({'vehicle_id': sn['id'], 'company_id': TEST_COMPANY_ID, 'status': 'Solicitată',
                  'short_notice': True, 'delivery_date': (TODAY + timedelta(days=10)).isoformat()})
    # A near-term delivery (tomorrow) that is still blocked.
    near = vrepo.create_vehicle({'order_ref': 'AW-FX-NEAR', 'model': 'A4', 'company_id': TEST_COMPANY_ID,
                                 'etapa_parc': 'În pregătire'})
    rrepo.create({'vehicle_id': near['id'], 'company_id': TEST_COMPANY_ID, 'status': 'Solicitată',
                  'delivery_date': (TODAY + timedelta(days=1)).isoformat()})
    _set_predare(near['id'], 'Blocat')

    flux = drepo.today(TEST_COMPANY_ID, TODAY)['flux']
    assert flux['receptii_in_clarificare'] == 1
    assert flux['reparatii_cmr_deschise'] == 1
    assert flux['preaviz_scurt'] == 1
    assert flux['livrari_2_zile_cu_blocaje'] == 1


def test_today_no_in_lucru_task_returns_none(require_real_db, logistics_cleanup):
    vrepo = LogisticsVehicleRepository()
    drepo = DashboardRepository()

    vrepo.create_vehicle({
        'order_ref': 'AW-TEST-8050', 'model': 'Seat Leon',
        'etapa_parc': 'În pregătire', 'company_id': TEST_COMPANY_ID,
    })

    snapshot = drepo.today(TEST_COMPANY_ID, TODAY)
    assert snapshot['activitate_in_lucru'] is None
    assert snapshot['activitati_azi'] == []
    assert snapshot['blocaje'] == 0
    assert snapshot['programari_azi'] == 0
    assert snapshot['masini_in_custodie'] == 1
    assert snapshot['situatia_parcului'] == {'În pregătire': 1}


def test_today_blocaje_counts_distinct_vehicles_not_tasks(require_real_db, logistics_cleanup):
    """Fix D (correctness): `blocaje` is "Mașini cu blocaje" (vehicles with
    blockages), not a raw task count -- a single vehicle with TWO Blocat
    tasks must still count as 1, not 2."""
    vrepo = LogisticsVehicleRepository()
    trepo = TaskRepository()
    drepo = DashboardRepository()

    double_blocked_vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-8201', 'model': 'Ford Kuga',
        'etapa_parc': 'În pregătire', 'company_id': TEST_COMPANY_ID,
    })
    trepo.create_task({
        'vehicle_id': double_blocked_vehicle['id'], 'action': 'Lipsă certificat',
        'type': 'Documente', 'status': 'Blocat',
        'block_reason': 'Lipsă document', 'block_next_action': 'Contact furnizor',
        'company_id': TEST_COMPANY_ID,
    })
    trepo.create_task({
        'vehicle_id': double_blocked_vehicle['id'], 'action': 'Lipsă piesă',
        'type': 'Îngrijire', 'status': 'Blocat',
        'block_reason': 'Lipsă piesă', 'block_next_action': 'Contact service',
        'company_id': TEST_COMPANY_ID,
    })

    single_blocked_vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-8202', 'model': 'Opel Corsa',
        'etapa_parc': 'În pregătire', 'company_id': TEST_COMPANY_ID,
    })
    trepo.create_task({
        'vehicle_id': single_blocked_vehicle['id'], 'action': 'Alt blocaj',
        'type': 'Documente', 'status': 'Blocat',
        'block_reason': 'x', 'block_next_action': 'y',
        'company_id': TEST_COMPANY_ID,
    })

    snapshot = drepo.today(TEST_COMPANY_ID, TODAY)

    # 2 vehicles with blockages (3 Blocat tasks total) -- COUNT(DISTINCT
    # vehicle_id), not COUNT(*).
    assert snapshot['blocaje'] == 2


def test_today_cross_company_isolation(require_real_db, logistics_cleanup, other_company_cleanup):
    vrepo = LogisticsVehicleRepository()
    trepo = TaskRepository()
    drepo = DashboardRepository()

    own_vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-8101', 'model': 'Dacia Duster',
        'etapa_parc': 'Expunere', 'company_id': TEST_COMPANY_ID,
    })
    own_task = trepo.create_task({
        'vehicle_id': own_vehicle['id'], 'action': 'Recepție programată',
        'type': 'Recepție', 'status': 'De făcut',
        'due_at': _at(TODAY), 'company_id': TEST_COMPANY_ID,
    })

    other_vehicle = vrepo.create_vehicle({
        'order_ref': 'AW-TEST-8102', 'model': 'VW Golf',
        'etapa_parc': 'Expunere', 'company_id': OTHER_COMPANY_ID,
    })
    trepo.create_task({
        'vehicle_id': other_vehicle['id'], 'action': 'Alt task blocat',
        'type': 'Documente', 'status': 'Blocat',
        'due_at': _at(TODAY), 'block_reason': 'x', 'block_next_action': 'y',
        'company_id': OTHER_COMPANY_ID,
    })

    snapshot = drepo.today(TEST_COMPANY_ID, TODAY)

    # The other tenant's vehicle/blocked task must not leak into our counts
    # or lists, even though it's due today too.
    assert {t['id'] for t in snapshot['activitati_azi']} == {own_task['id']}
    assert snapshot['masini_in_custodie'] == 1
    assert snapshot['blocaje'] == 0
    assert snapshot['situatia_parcului'] == {'Expunere': 1}
