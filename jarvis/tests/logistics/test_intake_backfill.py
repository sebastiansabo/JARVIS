"""Real-DB integration test for the intake upsert/backfill change —
`handle_transport_in_derulare` now matches an existing vehicle by order_ref
OR vin and backfills whatever identity/fields are missing, instead of
always returning `duplicate` with no write.

Covers:
  1. The create path now maps vin/model (not just order_ref/etapa/
     destinatie) from the payload.
  2. A vehicle seeded under a VIN-fallback order_ref (order_ref == vin --
     the import_centralizator.py convention for "no real order number
     yet") gets its order_ref backfilled to the real number once a push
     for the SAME vin brings one. Matched by vin, not order_ref -- the new
     order_ref never existed on any row before this event.
  3. A vehicle with order_ref already known but vin still NULL gets vin
     backfilled by a resend carrying it.
  4. A truly complete resend (nothing new to add) stays a `duplicate`
     no-op -- no write, no history row.
  5. A field marked confirmed by a human is never touched by backfill,
     even though it would otherwise qualify as "missing".
  6. A backfill that would collide with another vehicle's order_ref
     (globally UNIQUE) degrades gracefully: order_ref is left alone, other
     fields still backfill, no crash.
  7. The stale-event ordering guard in intake.py still runs first and
     still wins -- an older event is `ignored` before any handler (hence
     before any backfill logic) ever sees it.

Runs against localhost/defaultdb via the probe in conftest.py; seeds under
the sentinel `company_id=990002` and tears down via the `logistics_cleanup`
fixture (cascade-deletes tasks/history).

Invocation:
    DATABASE_URL=postgresql://localhost/defaultdb \
        venv/bin/python -m pytest jarvis/tests/logistics/test_intake_backfill.py -v
"""
from database import get_cursor, get_db, release_db
from logistics.repositories.history_repository import HistoryRepository
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services.intake import apply_event

from .conftest import TEST_COMPANY_ID


def test_create_maps_vin_and_model(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()

    order_ref = 'AW-BF-01'
    event = {
        'order_ref': order_ref,
        'code': 'Transport in derulare',
        'event_ts': 1000,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Intern',
            'vin': 'WVWZZZ1KZBF010001',
            'model': 'Dacia Duster',
        },
    }

    result = apply_event(event)
    assert result['result'] == 'created'

    vehicle = vehicle_repo.get_vehicle_by_id(result['vehicle_id'])
    assert vehicle['vin'] == 'WVWZZZ1KZBF010001'
    assert vehicle['model'] == 'Dacia Duster'


def test_vin_fallback_order_ref_backfilled_by_real_order(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()
    history_repo = HistoryRepository()

    vin = 'WVWZZZ1KZFALLBK01'
    seeded = vehicle_repo.create_vehicle({
        'order_ref': vin,  # VIN-fallback, like the Centralizator import
        'vin': vin,
        'model': '—',
        'destinatie': 'Intern',
        'company_id': TEST_COMPANY_ID,
    })

    real_order_ref = 'AW-BF-02'
    event = {
        'order_ref': real_order_ref,
        'code': 'Transport in derulare',
        'event_ts': 2000,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Intern',
            'vin': vin,
        },
    }

    result = apply_event(event)

    assert result['result'] == 'updated'
    assert result['vehicle_id'] == seeded['id']

    updated = vehicle_repo.get_vehicle_by_id(seeded['id'])
    assert updated['order_ref'] == real_order_ref
    assert updated['vin'] == vin

    # Exactly one vehicle for this company -- no second row was created.
    all_vehicles = vehicle_repo.list_vehicles({'company_id': TEST_COMPANY_ID})
    assert len(all_vehicles) == 1

    history_rows = history_repo.list_history_for_vehicle(seeded['id'])
    backfill_rows = [h for h in history_rows if h['event_type'] == 'intake_backfill']
    assert len(backfill_rows) == 1
    assert backfill_rows[0]['new_value']['order_ref'] == real_order_ref


def test_missing_vin_backfilled(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()

    order_ref = 'AW-BF-03'
    seeded = vehicle_repo.create_vehicle({
        'order_ref': order_ref,
        'destinatie': 'Intern',
        'company_id': TEST_COMPANY_ID,
    })
    assert seeded['vin'] is None

    event = {
        'order_ref': order_ref,
        'code': 'Transport in derulare',
        'event_ts': 1000,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Intern',
            'vin': 'WVWZZZ1KZBF030001',
        },
    }

    result = apply_event(event)
    assert result['result'] == 'updated'
    assert result['vehicle_id'] == seeded['id']

    updated = vehicle_repo.get_vehicle_by_id(seeded['id'])
    assert updated['vin'] == 'WVWZZZ1KZBF030001'
    assert updated['order_ref'] == order_ref  # unrelated field untouched


def test_true_duplicate_is_noop(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()
    history_repo = HistoryRepository()

    order_ref = 'AW-BF-04'
    event = {
        'order_ref': order_ref,
        'code': 'Transport in derulare',
        'event_ts': 1000,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Intern',
            'vin': 'WVWZZZ1KZBF040001',
            'model': 'Renault Clio',
        },
    }

    first = apply_event(event)
    assert first['result'] == 'created'

    second = apply_event(event)
    assert second['result'] == 'duplicate'
    assert second['vehicle_id'] == first['vehicle_id']

    vehicle = vehicle_repo.get_vehicle_by_id(first['vehicle_id'])
    assert vehicle['vin'] == 'WVWZZZ1KZBF040001'
    assert vehicle['model'] == 'Renault Clio'

    history_rows = history_repo.list_history_for_vehicle(first['vehicle_id'])
    backfill_rows = [h for h in history_rows if h['event_type'] == 'intake_backfill']
    assert len(backfill_rows) == 0


def test_confirmed_field_not_overwritten(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()

    order_ref = 'AW-BF-05'
    seeded = vehicle_repo.create_vehicle({
        'order_ref': order_ref,
        'destinatie': 'Intern',
        'confirmed_fields': {'vin': True},
        'company_id': TEST_COMPANY_ID,
    })
    assert seeded['vin'] is None

    event = {
        'order_ref': order_ref,
        'code': 'Transport in derulare',
        'event_ts': 1000,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Intern',
            'vin': 'WVWZZZ1KZBF050001',
        },
    }

    result = apply_event(event)

    # vin is confirmed -> the guard strips it from the candidate patch;
    # nothing else qualifies -> empty patch -> true no-op.
    assert result['result'] == 'duplicate'
    assert result['vehicle_id'] == seeded['id']

    updated = vehicle_repo.get_vehicle_by_id(seeded['id'])
    assert updated['vin'] is None


def test_order_ref_backfill_conflict_graceful(require_real_db, logistics_cleanup):
    """`other` holds the real order_ref already, but in a DIFFERENT
    company -- invisible to `get_vehicle_by_order_ref_or_vin`'s
    company-scoped initial lookup, so the event still matches `seeded` via
    vin (same as test_vin_fallback_order_ref_backfilled_by_real_order).
    order_ref's UNIQUE constraint is global, not partitioned by tenant
    (see LogisticsVehicleRepository docstrings) -- a same-company `other`
    would instead be matched directly by the initial order_ref lookup
    itself, never reaching the vin-fallback path at all, so a genuine
    "write would violate UNIQUE" conflict can only arise cross-company.
    The pre-check inside `_backfill_existing_vehicle` must catch this
    globally and drop order_ref from the patch rather than let the UPDATE
    raise an IntegrityError (never a 500)."""
    vehicle_repo = LogisticsVehicleRepository()

    vin = 'WVWZZZ1KZCONFLCT1'
    real_order_ref = 'AW-BF-06'
    # Distinct sentinel, deliberately NOT TEST_COMPANY_ID -- cleaned up
    # manually below since `logistics_cleanup` only scopes to
    # TEST_COMPANY_ID.
    other_company_id = 990003

    other = vehicle_repo.create_vehicle({
        'order_ref': real_order_ref,
        'destinatie': 'Export',
        'company_id': other_company_id,
    })
    try:
        seeded = vehicle_repo.create_vehicle({
            'order_ref': vin,  # VIN-fallback
            'vin': vin,
            'destinatie': 'Intern',
            'company_id': TEST_COMPANY_ID,
        })

        event = {
            'order_ref': real_order_ref,
            'code': 'Transport in derulare',
            'event_ts': 1000,
            'payload': {
                'company_id': TEST_COMPANY_ID,
                'destinatie': 'Intern',
                'vin': vin,
                'model': 'Skoda Octavia',
            },
        }

        # Must not crash / 500 despite the conflicting order_ref.
        result = apply_event(event)

        assert result['result'] == 'updated'
        assert result['vehicle_id'] == seeded['id']

        reloaded_seeded = vehicle_repo.get_vehicle_by_id(seeded['id'])
        assert reloaded_seeded['order_ref'] == vin  # NOT overwritten (conflict)
        assert reloaded_seeded['model'] == 'Skoda Octavia'  # other fields still backfill

        reloaded_other = vehicle_repo.get_vehicle_by_id(other['id'])
        assert reloaded_other['order_ref'] == real_order_ref  # untouched
    finally:
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute('DELETE FROM logistics_vehicles WHERE id = %s', (other['id'],))
            conn.commit()
        finally:
            release_db(conn)


def test_stale_event_still_ignored(require_real_db, logistics_cleanup):
    vehicle_repo = LogisticsVehicleRepository()

    order_ref = 'AW-BF-07'
    seeded = vehicle_repo.create_vehicle({
        'order_ref': order_ref,
        'destinatie': 'Intern',
        'last_event_ts': 500,
        'company_id': TEST_COMPANY_ID,
    })

    stale_event = {
        'order_ref': order_ref,
        'code': 'Transport in derulare',
        'event_ts': 100,  # older than last_event_ts=500
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Intern',
            'vin': 'WVWZZZ1KZBF070001',
        },
    }

    result = apply_event(stale_event)

    assert result['result'] == 'ignored'
    assert result['vehicle_id'] == seeded['id']

    unchanged = vehicle_repo.get_vehicle_by_id(seeded['id'])
    assert unchanged['vin'] is None
    assert unchanged['last_event_ts'] == 500


def test_backfill_stamps_last_event_ts_reactivating_stale_guard(require_real_db, logistics_cleanup):
    """Regression for the critical the review caught: a backfill must
    advance `last_event_ts` so the stale-event guard in intake.py becomes
    active for a Centralizator-seeded vehicle (which arrives with
    `last_event_ts` NULL). Without the stamp the guard stays permanently
    disabled for that row and a later OUT-OF-ORDER event would wrongly
    apply."""
    vehicle_repo = LogisticsVehicleRepository()

    vin = 'WVWZZZ1KZSTALE001'
    seeded = vehicle_repo.create_vehicle({
        'order_ref': vin,  # VIN-fallback, Centralizator-style
        'vin': vin,
        'model': '—',
        'destinatie': 'Intern',
        'company_id': TEST_COMPANY_ID,
    })
    # Centralizator import never sets a watermark -> the guard is dormant.
    assert seeded['last_event_ts'] is None

    real_order_ref = 'AW-BF-08'
    result = apply_event({
        'order_ref': real_order_ref,
        'code': 'Transport in derulare',
        'event_ts': 1000,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Intern',
            'vin': vin,
        },
    })
    assert result['result'] == 'updated'
    assert result['vehicle_id'] == seeded['id']

    after_backfill = vehicle_repo.get_vehicle_by_id(seeded['id'])
    assert after_backfill['order_ref'] == real_order_ref  # backfilled
    assert after_backfill['last_event_ts'] == 1000  # watermark stamped -> guard active

    # A later OUT-OF-ORDER event is now caught by the re-activated guard,
    # instead of slipping through onto a NULL-watermark row.
    stale = apply_event({
        'order_ref': real_order_ref,
        'code': 'ETA actualizat',
        'event_ts': 500,  # older than the 1000 just stamped
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'eta': '2026-12-09T09:00:00',
        },
    })
    assert stale['result'] == 'ignored'

    unchanged = vehicle_repo.get_vehicle_by_id(seeded['id'])
    assert unchanged['last_event_ts'] == 1000  # never moved backwards
    assert unchanged['order_ref'] == real_order_ref


def test_true_duplicate_match_advances_last_event_ts(require_real_db, logistics_cleanup):
    """A matched resend that backfills NOTHING is still `duplicate`, but
    must advance the watermark so the stale guard keeps tracking the
    latest event (not freeze at the first one)."""
    vehicle_repo = LogisticsVehicleRepository()

    order_ref = 'AW-BF-09'
    event = {
        'order_ref': order_ref,
        'code': 'Transport in derulare',
        'event_ts': 1000,
        'payload': {
            'company_id': TEST_COMPANY_ID,
            'destinatie': 'Intern',
            'vin': 'WVWZZZ1KZDUPADV01',
            'model': 'Renault Clio',
        },
    }
    created = apply_event(event)
    assert created['result'] == 'created'
    assert vehicle_repo.get_vehicle_by_id(created['vehicle_id'])['last_event_ts'] == 1000

    # Newer resend, nothing new to backfill -> duplicate, watermark advances.
    second = apply_event(dict(event, event_ts=2000))
    assert second['result'] == 'duplicate'
    assert second['vehicle_id'] == created['vehicle_id']

    assert vehicle_repo.get_vehicle_by_id(created['vehicle_id'])['last_event_ts'] == 2000
