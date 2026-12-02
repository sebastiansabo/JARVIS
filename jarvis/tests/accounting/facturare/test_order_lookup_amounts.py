"""per_line_amounts — per-car invoiced/proforma/status built on anexa_car_allocations.

Pure (no DB): feed invoice dicts + line prices + the storno->reversed map.
"""
import os
os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from accounting.facturare.services.order_lookup import per_line_amounts


def _inv(id, itype, total, lids, seq=1, date="2026-01-01"):
    return {"id": id, "invoice_type": itype, "total_amount_eur": total, "line_ids": lids,
            "split_mode": "proportional", "round_decimals": False,
            "sequence_number": seq, "issued_date": date}


def test_invoice_then_storno_then_final_nets_correctly():
    prices = {1: 10000.0, 2: 20000.0}
    invoices = [
        _inv(5, "PROFORMA", 30000, [1, 2], date="2026-01-01"),
        _inv(10, "INVOICE", 3000, [1, 2], date="2026-02-01"),   # 10% avans -> 1000/2000
        _inv(20, "STORNO", 3000, [1, 2], date="2026-03-01"),    # reverses inv 10
        _inv(30, "FINAL", 30000, [1, 2], date="2026-03-02"),    # 10000/20000
    ]
    reversed_map = {20: [10]}
    out = per_line_amounts(invoices, prices, reversed_map)
    # invoiced = avans(1000/2000) - storno(1000/2000) + final(10000/20000)
    assert out[1]["invoiced_eur"] == 10000.0
    assert out[2]["invoiced_eur"] == 20000.0
    assert out[1]["status"] == "INVOICED" and out[2]["status"] == "INVOICED"


def test_proforma_only_is_status_proforma_with_zero_invoiced():
    prices = {1: 10000.0, 2: 20000.0}
    invoices = [_inv(5, "PROFORMA", 3000, [1, 2])]  # proportional 1000/2000
    out = per_line_amounts(invoices, prices, {})
    assert out[1]["invoiced_eur"] == 0.0 and out[2]["invoiced_eur"] == 0.0
    assert out[1]["proforma_eur"] == 1000.0 and out[2]["proforma_eur"] == 2000.0
    assert out[1]["status"] == "PROFORMA" and out[2]["status"] == "PROFORMA"


def test_storno_only_reverses_the_lines_it_covers():
    # A storno reverses a MULTI-line invoice but covers only ONE of the lines —
    # only that line's portion is reversed; the other line stays invoiced.
    # (Real case: a bulk avans invoice, later stornoed per-car.)
    prices = {1: 10000.0, 2: 20000.0}
    invoices = [
        _inv(10, "INVOICE", 3000, [1, 2], date="2026-01-01"),  # 1000/2000
        _inv(20, "STORNO", 1000, [1], date="2026-02-01"),      # reverses #10 but covers ONLY line 1
    ]
    out = per_line_amounts(invoices, prices, {20: [10]})
    assert out[1]["invoiced_eur"] == 0.0       # line 1 reversed
    assert out[2]["invoiced_eur"] == 2000.0    # line 2 untouched
    assert out[2]["status"] == "INVOICED"


def test_unlinked_storno_reverses_its_own_total_on_covered_lines():
    # A storno with NO REVERSES link reverses its own total (stored negative),
    # sliced across the lines it covers — only those lines.
    prices = {1: 10000.0, 2: 20000.0}
    invoices = [
        _inv(10, "INVOICE", 3000, [1, 2], date="2026-01-01"),  # 1000/2000
        _inv(20, "STORNO", -1000, [1], date="2026-02-01"),     # unlinked; covers line 1; -1000
    ]
    out = per_line_amounts(invoices, prices, {})  # empty reversed_map -> unlinked
    assert out[1]["invoiced_eur"] == 0.0        # line 1 reversed by its own 1000
    assert out[2]["invoiced_eur"] == 2000.0     # line 2 untouched


def test_untouched_line_is_none():
    prices = {1: 10000.0, 2: 20000.0}
    invoices = [_inv(10, "INVOICE", 1000, [1])]  # only line 1
    out = per_line_amounts(invoices, prices, {})
    assert out[2]["status"] == "NONE" and out[2]["invoiced_eur"] == 0.0
    assert out[1]["status"] == "INVOICED"


def test_remaining_uses_full_final_even_with_a_legacy_storno():
    invoices = [
        {**_inv(10, "INVOICE", 2224, [1]), "invoice_number": 9200548},
        _inv(20, "STORNO", -44486, [1], date="2026-05-12"),
        {**_inv(30, "FINAL", 44486, [1], date="2026-05-12"), "invoice_number": 9201337},
    ]
    out = per_line_amounts(invoices, {1: 44486.0}, {})
    assert out[1]["remaining_eur"] == 0.0
    assert out[1]["invoiced_eur"] == 2224.0


def test_remaining_uses_the_final_per_car_or_sums_advances_without_stornos():
    invoices = [
        {**_inv(10, "INVOICE", 3000, [1, 2]), "invoice_number": 9200001},
        {**_inv(11, "INVOICE", 300, [2]), "invoice_number": 9200002},
        _inv(20, "STORNO", -3000, [1, 2], date="2026-02-01"),
        {**_inv(30, "FINAL", 8000, [1], date="2026-02-02"), "invoice_number": 9200003},
    ]
    out = per_line_amounts(invoices, {1: 10000.0, 2: 20000.0}, {20: [10]})
    assert out[1]["remaining_eur"] == 2000.0
    assert out[2]["remaining_eur"] == 17700.0


def test_remaining_prefers_the_latest_active_final_and_can_use_archived_finals():
    invoices = [
        {**_inv(10, "FINAL", 5000, [1]), "invoice_number": 9200001},
        {**_inv(20, "FINAL", 8000, [1], date="2026-02-01"), "invoice_number": 9200002},
        {**_inv(30, "FINAL", 9000, [1, 2], date="2026-02-02"),
         "invoice_number": 9200003, "archived": True},
    ]
    out = per_line_amounts(invoices, {1: 10000.0, 2: 20000.0}, {})
    assert out[1]["remaining_eur"] == 2000.0
    assert out[2]["remaining_eur"] == 14000.0
