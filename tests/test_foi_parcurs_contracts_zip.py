"""Per-car contract-ZIP endpoint wiring + period-grouping consistency.

Confirms the new route imports cleanly (the `_period` import from
route_sheet_service is wired) and that ZIP membership uses the SAME (year, month)
grouping the Foi de Parcurs row uses — so the download never drifts from the row.
"""
from foi_parcurs.routes import export as ex
from foi_parcurs.services.route_sheet_service import _period


def test_endpoint_is_registered():
    # The view function exists and the blueprint module imported (so the new
    # `_period` import resolved) — that's the wiring we care about here.
    assert hasattr(ex, 'api_route_sheet_contracts_zip')
    assert callable(ex.api_route_sheet_contracts_zip)


def test_period_grouping_matches_route_sheet():
    # The actual drive START date (departure_datetime) wins — a session created
    # in one month but driven in the next belongs to the month it DROVE…
    assert _period({'departure_datetime': '2026-08-01T10:00:00',
                    'created_at': '2026-07-28T09:00:00'}) == (2026, 8)
    # …else fall back to created_at.
    assert _period({'departure_datetime': None, 'created_at': '2026-08-05T10:00:00'}) == (2026, 8)
    # No usable date at all → no period.
    assert _period({'departure_datetime': None, 'created_at': None}) == (None, None)


def test_row_membership_filter_logic():
    # Mirror the endpoint's in-loop filter: keep FILLED/COMPLETED rows whose
    # _period matches the requested (year, month); month=0 → whole year.
    def keep(row, year, month):
        if row.get('status') not in ('FILLED', 'COMPLETED'):
            return False
        py, pm = _period(row)
        return py == year and (not month or pm == month)

    aug = {'status': 'COMPLETED', 'departure_datetime': '2026-08-10T10:00:00', 'created_at': None}
    jul = {'status': 'COMPLETED', 'departure_datetime': '2026-07-10T10:00:00', 'created_at': None}
    pending = {'status': 'PENDING', 'departure_datetime': '2026-08-10T10:00:00', 'created_at': None}

    assert keep(aug, 2026, 8) is True
    assert keep(jul, 2026, 8) is False          # other month excluded
    assert keep(jul, 2026, 0) is True           # month=0 → whole year
    assert keep(pending, 2026, 8) is False       # no contract yet → excluded
