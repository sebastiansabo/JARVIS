"""Real-DB integration test for the intake service's stale-event guard —
Task 4 of the spine plan.

Two scenarios:
  1. An older event (event_ts < vehicle.last_event_ts) arriving for an
     order that already has a vehicle row must be ignored *before* it ever
     reaches a rule handler — so a late/out-of-order jarvis-alpha delivery
     can never clobber a human-confirmed field (e.g. the bay a car was
     actually received into; design spec §2 acceptance test 3).
  2. A genuinely newer event must still be applied *and* advance
     last_event_ts — proving the guard only blocks strictly older
     deliveries, it doesn't freeze the vehicle once last_event_ts is set
     (this also closes the "last_event_ts not stamped on ETA update"
     minor deferred from Task 3).

Runs against localhost/defaultdb via the probe in conftest.py; seeds under
the sentinel `company_id=990002`. `logistics_cleanup` cascade-deletes
logistics_vehicles (-> tasks/history); the one logistics_locations/
logistics_positions row this file needs (to satisfy position_id's FK) is
created/deleted by the local `bay` fixture below.

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb \
        venv/bin/python -m pytest jarvis/tests/logistics/test_intake_stale.py -v
"""
import uuid

import pytest

from database import get_cursor, get_db, release_db
from logistics.repositories.location_repository import LocationRepository, PositionRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services.intake import apply_event
from logistics.services.rules import _apply_confirmed_guard, _forward_watermark

from .conftest import TEST_COMPANY_ID


@pytest.fixture
def bay(require_real_db):
    """One real logistics_positions row — the FK target for
    logistics_vehicles.position_id. Deleted after the test:
    `logistics_cleanup` only cascades from logistics_vehicles, which never
    reaches logistics_locations/logistics_positions.

    `code` is globally UNIQUE on both tables, and the sentinel company_id
    is shared across worktrees against the same localhost DB (per repo
    convention), so a fixed literal could collide with a concurrent run —
    suffix with a fresh uuid to make this fixture self-isolating.
    """
    location_repo = LocationRepository()
    position_repo = PositionRepository()

    suffix = uuid.uuid4().hex[:8]
    location = location_repo.create_location({
        'name': 'Test Yard (stale-guard)',
        'code': f'TST-STALE-{suffix}',
        'company_id': TEST_COMPANY_ID,
    })
    position = position_repo.create_position({
        'location_id': location['id'],
        'code': f'A-STALE-{suffix}',
        'company_id': TEST_COMPANY_ID,
    })
    try:
        yield position
    finally:
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_positions WHERE id = %s', (position['id'],))
            cur.execute('DELETE FROM logistics_locations WHERE id = %s', (location['id'],))
            conn.commit()
        finally:
            release_db(conn)


def test_apply_confirmed_guard_strips_only_confirmed_fields():
    """`_apply_confirmed_guard` is a pure filter (reads only
    vehicle['confirmed_fields']) — no DB needed. Direct coverage proving it
    actually strips a human-confirmed column from an intake update while
    letting a non-confirmed column through. Task 9 (Confirmă recepția) sets
    confirmed_fields={vin, location_id, position_id, …}: true and relies on
    this guard to protect them from later intake overwrites."""
    vehicle = {'confirmed_fields': {'position_id': True}}
    patch = {'position_id': 777, 'destinatie': 'Export'}

    filtered = _apply_confirmed_guard(vehicle, patch)

    # Confirmed field stripped — intake must not overwrite it.
    assert 'position_id' not in filtered
    # Non-confirmed field passes through unchanged.
    assert filtered == {'destinatie': 'Export'}


def test_older_event_does_not_overwrite_confirmed_bay(require_real_db, bay, logistics_cleanup):
    # `bay` set up before `logistics_cleanup` so teardown runs in the
    # opposite (LIFO) order: the vehicle (FK'd to the position) is deleted
    # by `logistics_cleanup` before `bay` deletes the position itself.
    vehicle_repo = LogisticsVehicleRepository()

    order_ref = 'AW-STALE-01'
    vehicle = vehicle_repo.create_vehicle({
        'order_ref': order_ref,
        'destinatie': 'Intern',
        'position_id': bay['id'],
        'confirmed_fields': {'position_id': True},
        'last_event_ts': 200,
        'company_id': TEST_COMPANY_ID,
    })

    stale_event = {
        'order_ref': order_ref,
        'code': 'Transport in derulare',
        'event_ts': 100,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Extern',
            # A different bay — never persisted, since the stale guard
            # must stop this event before any handler touches the row.
            'position_id': bay['id'] + 999999,
        },
    }
    result = apply_event(stale_event)

    assert result['result'] == 'ignored'
    assert result['vehicle_id'] == vehicle['id']

    fetched = vehicle_repo.get_vehicle_by_id(vehicle['id'])
    assert fetched['position_id'] == bay['id']
    assert fetched['destinatie'] == 'Intern'
    assert fetched['last_event_ts'] == 200


def test_forward_watermark_is_monotonic():
    """`_forward_watermark` (pure — no DB) is the write-layer enforcement
    that `last_event_ts` only ever advances. It returns the ts to stamp
    only when strictly newer than what's recorded, else None (nothing to
    stamp). This is what keeps the ordering guard's watermark from
    regressing even on a path the guard didn't cover (e.g. a cross-company
    `ETA actualizat`, which matches order_ref globally)."""
    # Advances from an unset watermark (Centralizator-seeded row).
    assert _forward_watermark({'last_event_ts': None}, 500) == 500
    # Advances strictly forward.
    assert _forward_watermark({'last_event_ts': 500}, 900) == 900
    # Refuses to regress on an older event — the bug this guards against.
    assert _forward_watermark({'last_event_ts': 900}, 500) is None
    # Refuses an equal ts (already recorded — nothing to stamp).
    assert _forward_watermark({'last_event_ts': 900}, 900) is None
    # Nothing to stamp when the event carries no ts (would NULL the guard).
    assert _forward_watermark({'last_event_ts': 900}, None) is None


def test_older_event_matched_by_vin_is_ignored(require_real_db, logistics_cleanup):
    """An out-of-order event that matches an existing vehicle by VIN (its
    order_ref having since been backfilled to the real number) must be
    caught by the stale guard exactly like an order_ref match — the guard's
    lookup has to use the same order_ref-OR-vin key the handlers do, or the
    event slips past the guard, reaches the handler, and drags
    last_event_ts *backward*, silently re-opening the ordering guard for
    every later event on that row.

    Reproduces the staging e2e regression: a Centralizator-seeded
    vin-fallback vehicle got its real order number from a push, then a
    replayed older push carrying a *different* order_ref but the same VIN
    reset last_event_ts from a high watermark down to the stale event's ts.
    """
    vehicle_repo = LogisticsVehicleRepository()

    vin = 'WTESTVIN00000001'
    vehicle = vehicle_repo.create_vehicle({
        'order_ref': 'AW-REAL-01',        # already a real order number
        'vin': vin,
        'destinatie': 'Intern',
        'last_event_ts': 2000,            # high watermark
        'company_id': TEST_COMPANY_ID,
    })

    stale_by_vin = {
        'order_ref': 'AW-OTHER-99',       # NOT the vehicle's order_ref
        'code': 'Transport in derulare',
        'event_ts': 1000,                 # strictly older than 2000
        'payload': {'company_id': TEST_COMPANY_ID, 'vin': vin, 'model': 'STALE'},
    }
    result = apply_event(stale_by_vin)

    # Caught by the guard before dispatch -> ignored, nothing touched.
    assert result['result'] == 'ignored'
    assert result['vehicle_id'] == vehicle['id']

    fetched = vehicle_repo.get_vehicle_by_id(vehicle['id'])
    assert fetched['last_event_ts'] == 2000       # watermark NOT regressed
    assert fetched['order_ref'] == 'AW-REAL-01'   # identity unchanged
    assert fetched['model'] is None               # stale model not applied


def test_handler_stale_event_does_not_regress_watermark(require_real_db, logistics_cleanup):
    """Drive a stale event THROUGH a handler to the write layer, bypassing
    intake.py's guard entirely (a cross-company / company_id-omitting event
    can do exactly this, since the guard is company-scoped while
    handle_eta_actualizat matches order_ref globally). Proves
    `_forward_watermark` keeps last_event_ts from regressing at the write
    layer itself — reverting either stamp site to an unconditional
    assignment would fail here, even though the guard-level test
    (short-circuited to `ignored` before dispatch) would still pass.
    """
    from logistics.repositories.history_repository import HistoryRepository
    from logistics.repositories.task_repository import TaskRepository
    from logistics.services.rules import RuleContext, handle_transport_in_derulare

    vehicle_repo = LogisticsVehicleRepository()
    order_ref = 'AW-STALE-HANDLER'
    vehicle = vehicle_repo.create_vehicle({
        'order_ref': order_ref,
        'vin': 'WTESTVIN00000002',
        'model': 'Audi A6',
        'destinatie': 'Intern',
        'last_event_ts': 2000,
        'company_id': TEST_COMPANY_ID,
    })

    ctx = RuleContext(
        order_ref=order_ref,
        payload={'company_id': TEST_COMPANY_ID, 'vin': 'WTESTVIN00000002', 'model': 'STALE'},
        event_ts=1000,  # strictly older than the row's watermark (2000)
        company_id=TEST_COMPANY_ID,
        vehicle_repo=vehicle_repo,
        task_repo=TaskRepository(),
        history_repo=HistoryRepository(),
    )
    handle_transport_in_derulare(ctx)

    fetched = vehicle_repo.get_vehicle_by_id(vehicle['id'])
    assert fetched['last_event_ts'] == 2000    # not dragged down to 1000
    assert fetched['model'] == 'Audi A6'        # real value never overwritten


def test_newer_event_still_advances_last_event_ts(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()

    order_ref = 'AW-STALE-02'
    created = apply_event({
        'order_ref': order_ref,
        'code': 'Transport in derulare',
        'event_ts': 1000,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Intern',
            'eta': '2026-12-01T10:00:00',
        },
    })
    assert created['result'] == 'created'

    vehicle = vehicle_repo.get_vehicle_by_id(created['vehicle_id'])
    assert vehicle['last_event_ts'] == 1000

    updated = apply_event({
        'order_ref': order_ref,
        'code': 'ETA actualizat',
        'event_ts': 2000,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'eta': '2026-12-05T09:00:00',
        },
    })
    assert updated['result'] == 'updated'

    vehicle = vehicle_repo.get_vehicle_by_id(created['vehicle_id'])
    assert vehicle['last_event_ts'] == 2000
