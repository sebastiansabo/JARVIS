"""Route-sheet 'Locul / Scopul' rules.

A client session stays a test drive (is_td) regardless of distance — but past
the company's td_km_max (fp_km_configs, default 50, inclusive) its label reads
'Comodat / Test Drive {model}' instead of plain 'Test Drive {model}' (commits
3b7a6fa22 + 0c81ee78e; cosmetic only). It must still never flip into the
internal-trip label. Internal (company) sessions are LISTED on the foaie since
d9f89508d — their scop is the drive's Comentariu, else 'Deplasare în interes de
serviciu' — and the `include_internal=False` export toggle (3b7a6fa22) drops
them from the listing while keeping the month's odometer span, so their KM
surfaces as a gap.
"""
import os, sys
os.environ.setdefault('DATABASE_URL', 'postgresql://test:test@localhost:5432/test')
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'jarvis'))

from foi_parcurs.services import route_sheet_service as rss


class _FakeFpRepo:
    """Minimal stand-in: aggregate_month only calls get_contracts + query_all."""
    def __init__(self, rows):
        self._rows = rows

    def get_contracts(self, **kwargs):
        return list(self._rows), len(self._rows)

    def query_all(self, *args, **kwargs):
        return []


class _FakeVehRepo:
    def get_by_vin(self, vin):
        return {'mark': 'MG', 'model': 'MG ZS HEV', 'company_id': None}


def _run(monkeypatch, rows, year=2026, month=8, include_internal=True):
    monkeypatch.setattr(rss, '_fp_repo', _FakeFpRepo(rows))
    monkeypatch.setattr(rss, '_veh_repo', _FakeVehRepo())
    # company_id=None on every row keeps aggregate_month off the DB-backed
    # prestator / td_km_max lookups (they're gated on a company id → td_max 50).
    return rss.aggregate_month('LSJW1', year, month, include_internal=include_internal)


def _session(**over):
    base = {
        'id': 1, 'vin': 'LSJW1', 'company_id': None, 'is_internal': False,
        'distance_km': 20, 'km_start': 1000, 'km_end': 1020,
        'departure_datetime': '2026-08-01 10:00:00',
        'created_at': '2026-08-01 10:00:00',
        'client_name': 'Ion Pop', 'year': 2026, 'month': 8,
    }
    base.update(over)
    return base


def test_client_session_over_td_max_reads_comodat_but_stays_td(monkeypatch):
    # 500 km client trip — past the 50 km td_km_max it reads as a courtesy loan
    # ('Comodat / Test Drive …', commits 3b7a6fa22 + 0c81ee78e) but stays a test
    # drive (is_td) and must NOT flip into the internal-trip label.
    data = _run(monkeypatch, [_session(distance_km=500, km_end=1500)])
    trip = data['trips'][0]
    assert trip['traseu'] == 'Comodat / Test Drive MG MG ZS HEV'
    assert trip['is_td'] is True
    # Threshold is inclusive: exactly td_max (default 50) stays a plain Test Drive.
    data = _run(monkeypatch, [_session(distance_km=50, km_end=1050)])
    assert data['trips'][0]['traseu'] == 'Test Drive MG MG ZS HEV'
    assert data['trips'][0]['is_td'] is True


def test_internal_session_listed_by_default_excluded_by_toggle(monkeypatch):
    # Since d9f89508d internal (company) drives are listed on the foaie as their
    # own rows: not a TD, scop = Comentariu (else the generic purpose), driver =
    # the advisor (b2f40076d). The include_internal=False export toggle
    # (3b7a6fa22) still drops them from the listing.
    row = _session(id=2, is_internal=True, km_start=1500, km_end=1505,
                   client_name='', advisor_name='Firma')
    data = _run(monkeypatch, [row])
    assert len(data['trips']) == 1
    trip = data['trips'][0]
    assert trip['is_td'] is False
    assert trip['traseu'] == 'Deplasare în interes de serviciu'  # no Comentariu
    assert trip['driver'] == 'Firma'
    data = _run(monkeypatch, [row], include_internal=False)
    assert data['trips'] == []


def test_null_is_internal_defaults_to_client(monkeypatch):
    # Legacy rows with NULL is_internal are treated as client → Test Drive.
    data = _run(monkeypatch, [_session(is_internal=None)])
    assert data['trips'][0]['traseu'].startswith('Test Drive')
    assert data['trips'][0]['is_td'] is True


def test_missed_sessions_excluded_from_route_sheet(monkeypatch):
    # Ratate (td_status='missed') never drove — kept out of the sheet entirely.
    rows = [
        _session(id=1, td_status='complete'),
        _session(id=2, td_status='missed', km_start=2000, km_end=2050),
    ]
    data = _run(monkeypatch, rows)
    assert len(data['trips']) == 1  # the missed row is dropped


def test_non_missed_statuses_are_kept(monkeypatch):
    # Everything that isn't 'missed' stays (driving/complete/late/planned…).
    rows = [_session(id=1, td_status='driving'), _session(id=2, td_status='complete')]
    data = _run(monkeypatch, rows)
    assert len(data['trips']) == 2


def test_grace_hours_is_six():
    # No-shows are archived 6h after departure (was 8).
    from foi_parcurs.session_lifecycle import GRACE_HOURS
    assert GRACE_HOURS == 6


def test_internal_drives_excluded_and_km_becomes_gap(monkeypatch):
    # With the include_internal=False export toggle (3b7a6fa22), an internal
    # (company) drive between two client drives isn't listed on the foaie; its
    # 100 km stays in the total and surfaces as a gap.
    rows = [
        _session(id=1, is_internal=False, td_status='complete', km_start=1000, km_end=1100),
        _session(id=2, is_internal=True, td_status='driving', km_start=1100, km_end=1200,
                 client_name='', advisor_name='Firma'),
        _session(id=3, is_internal=False, td_status='complete', km_start=1200, km_end=1300),
    ]
    data = _run(monkeypatch, rows, include_internal=False)
    assert len(data['trips']) == 2                         # internal not listed
    assert all(t['is_td'] for t in data['trips'])          # only the client drives
    assert data['totals']['km'] == 300                     # its 100 km still counted
    from foi_parcurs.services.route_sheet_service import _rows_with_gaps
    gaps = [r for r in _rows_with_gaps(data['trips']) if r['gap']]
    assert len(gaps) == 1 and gaps[0]['distance_km'] == 100  # reflected as a gap


def test_period_uses_departure_not_created():
    # A session created in July but DRIVEN on Aug 1 belongs to August's foaie.
    assert rss._period({'departure_datetime': '2026-08-01 09:00:00',
                        'created_at': '2026-07-30 10:00:00'}) == (2026, 8)
    # No departure → fall back to created_at.
    assert rss._period({'departure_datetime': None,
                        'created_at': '2026-07-15 10:00:00'}) == (2026, 7)


def test_next_month_client_gated_out_of_month(monkeypatch):
    # A client that drove Aug 1 must not appear in July's foaie.
    rows = [
        _session(id=1, td_status='complete', km_start=5651, km_end=5699,
                 departure_datetime='2026-07-28 10:00:00'),
        _session(id=2, td_status='complete', km_start=5699, km_end=5740,
                 departure_datetime='2026-08-01 10:00:00', client_name='Anca'),
    ]
    data = _run(monkeypatch, rows, year=2026, month=7)
    assert len(data['trips']) == 1                         # only the July drive
    assert data['trips'][0]['km_end'] == 5699


def test_boundary_internal_drive_is_trailing_gap(monkeypatch):
    # July, exported with include_internal=False (3b7a6fa22): two client drives,
    # plus an internal drive at the odometer edge (after the last client) and a
    # next-month client. The internal 7 km stays as a trailing gap in July; the
    # next-month client is gated out.
    rows = [
        _session(id=1, td_status='complete', km_start=5651, km_end=5699,
                 departure_datetime='2026-07-28 10:00:00'),
        _session(id=2, td_status='complete', km_start=5699, km_end=5740,
                 departure_datetime='2026-07-31 10:00:00'),
        _session(id=3, is_internal=True, td_status='driving', km_start=5740, km_end=5747,
                 departure_datetime='2026-07-30 10:00:00', client_name='', advisor_name='Firma'),
        _session(id=4, td_status='complete', km_start=5747, km_end=5753,
                 departure_datetime='2026-08-01 10:00:00', client_name='Anca'),
    ]
    data = _run(monkeypatch, rows, year=2026, month=7, include_internal=False)
    assert len(data['trips']) == 2                         # two July client drives
    assert data['totals']['km'] == 96                      # 5651→5747 incl. the internal 7 km
    assert data['totals']['km_end'] == 5747
    from foi_parcurs.services.route_sheet_service import _rows_with_gaps
    gaps = [r for r in _rows_with_gaps(data['trips'], data['totals']['km_start'], data['totals']['km_end'])
            if r['gap']]
    assert len(gaps) == 1 and gaps[0]['distance_km'] == 7   # trailing internal gap
    assert gaps[0]['km_start'] == 5740 and gaps[0]['km_end'] == 5747
