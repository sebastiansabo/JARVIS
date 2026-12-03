"""Pure builders for the CarPark finances integration — totals, by-type, EUR.

DB-free: the builders take plain dicts (vehicle row + per-type cost/revenue rows,
already summed to EUR by the repo) and compose the JSON-ready per-car payload.
"""
import os
os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')
import database  # noqa: F401  prime the import graph before core.integrations

from core.integrations.routes_carpark import _build_result, _build_results

VEH = {
    "id": 1, "vin": "WP1ZZZ9YZKDA61517", "nr_stoc": "GW2436", "company_id": 11,
    "sale_price": 61000, "sale_date": "2026-10-14",
    "acquisition_currency": "EUR", "purchase_price_net": 48000, "purchase_vat_rate": 21,
}


def test_build_result_totals_and_breakdown():
    r = _build_result(
        VEH,
        [{"cost_type": "repair", "total_eur": 1200.0}, {"cost_type": "insurance", "total_eur": 950.0}],
        [{"revenue_type": "rental", "total_eur": 800.0}],
    )
    assert r["vin"] == "WP1ZZZ9YZKDA61517" and r["nr_stoc"] == "GW2436" and r["currency"] == "EUR"
    assert r["expenses"]["acquisition_eur"] == 48000.0
    assert r["expenses"]["costs_by_type"] == {"repair": 1200.0, "insurance": 950.0}
    assert r["expenses"]["costs_eur"] == 2150.0
    assert r["expenses"]["total_eur"] == 50150.0
    assert r["income"]["sale_eur"] == 61000.0
    assert r["income"]["revenues_by_type"] == {"rental": 800.0}
    assert r["income"]["total_eur"] == 61800.0
    assert r["profit_eur"] == 11650.0


def test_unsold_car_sale_null():
    r = _build_result({**VEH, "sale_price": None, "sale_date": None}, [], [])
    assert r["income"]["sale_eur"] is None
    assert r["income"]["sale_date"] is None
    assert r["income"]["total_eur"] == 0.0
    assert r["expenses"]["costs_by_type"] == {}
    assert r["profit_eur"] == -48000.0


def test_ron_legacy_acquisition_uses_net_buy():
    v = {**VEH, "acquisition_currency": "RON", "acquisition_price": 200000,
         "acquisition_exchange_rate": 5.0, "purchase_price_net": None}
    assert _build_result(v, [], [])["expenses"]["acquisition_eur"] == 40000.0


def test_sale_revenue_not_double_counted():
    # The sale is recorded BOTH on v.sale_price AND as a revenue_type='sale' row;
    # it must be counted once (via sale_eur), and the 'sale' revenue excluded from
    # revenues_by_type/revenues_eur.
    r = _build_result(
        VEH,  # sale_price = 61000
        [],
        [{"revenue_type": "sale", "total_eur": 61000.0},
         {"revenue_type": "rental", "total_eur": 800.0}],
    )
    assert r["income"]["sale_eur"] == 61000.0
    assert r["income"]["revenues_by_type"] == {"rental": 800.0}
    assert r["income"]["revenues_eur"] == 800.0
    assert r["income"]["total_eur"] == 61800.0


def test_sale_from_revenue_when_no_sale_price():
    # Car with no v.sale_price but a 'sale' revenue row → sale_eur falls back to it.
    r = _build_result(
        {**VEH, "sale_price": None, "sale_date": None},
        [],
        [{"revenue_type": "sale", "total_eur": 50000.0}],
    )
    assert r["income"]["sale_eur"] == 50000.0
    assert r["income"]["revenues_by_type"] == {}
    assert r["income"]["total_eur"] == 50000.0


def test_build_results_not_found_dedup_and_case():
    results, not_found = _build_results(
        ["wp1zzz9yzkda61517", " WP1ZZZ9YZKDA61517 ", "UNKNOWNVIN0000001"],
        [VEH], {1: []}, {1: []},
    )
    assert len(results) == 1
    assert results[0]["vin"] == "WP1ZZZ9YZKDA61517"
    assert not_found == ["UNKNOWNVIN0000001"]
