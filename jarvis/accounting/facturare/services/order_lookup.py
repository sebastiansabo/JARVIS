"""Per-order (per-car) invoicing rollup for external consumers (jarvis-alpha).

Reuses the module's single source of truth for per-car amounts
(``anexa_car_allocations``) and the invoice state machine, so the figures agree
with the Comenzi Externe detail view and the PDFs.
"""
import json as _json

from .advance_alloc import (
    anexa_car_allocations, _allocate_one, _alloc_order_key, WHOLE_EUR, CENTS,
)


def _covered(inv: dict, line_prices: dict) -> set:
    """Lines an invoice covers; a null/empty ``line_ids`` means ALL lines."""
    raw = inv.get("line_ids")
    if isinstance(raw, str):
        raw = _json.loads(raw)
    return set(raw) if raw else set(line_prices.keys())


def fiscal_invoice_priority(invoice: dict) -> tuple:
    """Prefer a final, then an active document, then the latest date and number."""
    return (invoice.get("invoice_type") == "FINAL", not invoice.get("archived"),
            str(invoice.get("issued_date") or ""), invoice.get("invoice_number") or 0)


def per_line_amounts(invoices: list, line_prices: dict, reversed_map: dict) -> dict:
    """Per-car invoiced, proforma, remaining EUR and status for one anexa.

    ``invoices`` are the anexa's invoice rows; ``line_prices`` is
    ``{line_id: selling_price_eur}``; ``reversed_map`` is
    ``{storno_invoice_id: [reversed_invoice_id, ...]}`` (from
    facturare_invoice_links). Amounts for Alpha use the issued FINAL or the sum
    of issued advances. Stornos affect proforma totals and coverage status.
    """
    alloc = anexa_car_allocations(invoices, line_prices)  # PROFORMA/INVOICE/FINAL only
    type_by_id = {inv["id"]: inv["invoice_type"] for inv in invoices}
    net_invoiced = {lid: 0.0 for lid in line_prices}
    proforma = {lid: 0.0 for lid in line_prices}

    advance_amounts = dict.fromkeys(line_prices, 0.0)
    latest_finals = {}
    for inv in invoices:
        itype = inv["invoice_type"]
        shares = alloc.get(inv["id"], {})
        number = inv.get("invoice_number")
        if itype in ("INVOICE", "FINAL"):
            final_priority = fiscal_invoice_priority(inv)
            for lid, amt in shares.items():
                net_invoiced[lid] = net_invoiced.get(lid, 0.0) + amt
                if number is None:
                    continue
                if itype == "INVOICE":
                    advance_amounts[lid] = advance_amounts.get(lid, 0.0) + amt
                elif lid not in latest_finals or final_priority > latest_finals[lid][0]:
                    latest_finals[lid] = (final_priority, amt)
        elif itype == "PROFORMA":
            for lid, amt in shares.items():
                proforma[lid] = proforma.get(lid, 0.0) + amt

    # Reverse the booked shares for coverage status and proforma totals.
    storno_track = {}
    for inv in sorted((i for i in invoices if i["invoice_type"] == "STORNO"),
                      key=_alloc_order_key):
        storno_lines = _covered(inv, line_prices)
        targets = reversed_map.get(inv["id"])
        if targets:
            for rid in targets:
                rtype = type_by_id.get(rid)
                for lid, amt in alloc.get(rid, {}).items():
                    if lid not in storno_lines:
                        continue
                    if rtype in ("INVOICE", "FINAL"):
                        net_invoiced[lid] = net_invoiced.get(lid, 0.0) - amt
                    elif rtype == "PROFORMA":
                        proforma[lid] = proforma.get(lid, 0.0) - amt
        else:
            covered = list(storno_lines)
            quant = CENTS if inv.get("round_decimals") else WHOLE_EUR
            shares = _allocate_one(abs(float(inv["total_amount_eur"])), covered, line_prices,
                                   inv.get("split_mode", "equal"), quant,
                                   {lid: storno_track.get(lid, 0.0) for lid in covered})
            for lid, amt in shares.items():
                net_invoiced[lid] = net_invoiced.get(lid, 0.0) - amt
                proforma[lid] = proforma.get(lid, 0.0) - amt
                storno_track[lid] = storno_track.get(lid, 0.0) + amt

    out = {}
    for lid in line_prices:
        final = latest_finals.get(lid)
        billed = final[1] if final else advance_amounts[lid]
        inv_e = round(max(billed, 0.0), 2)
        remaining = round(max(line_prices[lid] - billed, 0.0), 2)
        pro_e = round(max(proforma.get(lid, 0.0), 0.0), 2)
        coverage = round(max(net_invoiced.get(lid, 0.0), 0.0), 2)
        status = "INVOICED" if coverage > 0.005 else ("PROFORMA" if pro_e > 0.005 else "NONE")
        out[lid] = {"invoiced_eur": inv_e, "proforma_eur": pro_e,
                    "remaining_eur": remaining, "status": status,
                    "final_priority": final[0] if final else None}
    return out


def _reversed_map(repo, invoices: list) -> dict:
    """``{storno_invoice_id: [reversed_invoice_id, ...]}`` from facturare_invoice_links."""
    storno_ids = [inv["id"] for inv in invoices if inv["invoice_type"] == "STORNO"]
    if not storno_ids:
        return {}
    ph = ",".join(["%s"] * len(storno_ids))
    links = repo.query_all(
        f"SELECT source_invoice_id, target_invoice_id FROM facturare_invoice_links "
        f"WHERE target_invoice_id IN ({ph}) AND link_type = 'REVERSES'",
        tuple(storno_ids)) or []
    m = {}
    for lnk in links:
        m.setdefault(lnk["target_invoice_id"], []).append(lnk["source_invoice_id"])
    return m


def enrich_orders(repo, state_machine, order_numbers: list) -> dict:
    """``{nr_comanda: {car_value_eur, advance_invoiced_eur, remaining_to_invoice_eur,
    car_status, next_step}}`` for the given order numbers.

    ``repo`` is an InvoiceStorageRepository; ``state_machine`` an
    InvoiceStateMachine. Orders with no anexa line are simply absent. ``next_step``
    is the anexa-level action list from the state machine (``[]`` once finalized).
    """
    orders = [o.strip() for o in order_numbers if o and o.strip()]
    if not orders:
        return {}
    rows = repo.query_all(
        "SELECT id, anexa_id, btrim(nr_comanda) AS nr_comanda, selling_price_eur "
        "FROM facturare_anexa_lines WHERE btrim(nr_comanda) = ANY(%s)",
        (orders,)) or []

    by_anexa = {}
    for r in rows:
        by_anexa.setdefault(r["anexa_id"], []).append(r)

    result = {}
    final_priorities = {}
    for anexa_id, line_rows in by_anexa.items():
        all_lines = repo.get_lines_by_anexa(anexa_id)
        line_prices = {l["id"]: float(l["selling_price_eur"]) for l in all_lines}
        invoices = repo.get_invoices_by_anexa(anexa_id)
        amounts = per_line_amounts(invoices, line_prices, _reversed_map(repo, invoices))
        next_step = state_machine.get_next_actions(anexa_id)
        for r in line_rows:
            order = r["nr_comanda"]
            value = float(r["selling_price_eur"])
            a = amounts.get(r["id"], {"invoiced_eur": 0.0, "remaining_eur": value, "status": "NONE"})
            # Imported orders can appear on multiple anexes. Keep the final's
            # amounts even if another anexa for the same order has only advances.
            priority = a.get("final_priority")
            if order in final_priorities and (priority is None or priority <= final_priorities[order]):
                continue
            if priority is not None:
                final_priorities[order] = priority
            result[order] = {
                "car_value_eur": round(value, 2),
                "advance_invoiced_eur": a["invoiced_eur"],
                "remaining_to_invoice_eur": round(max(a["remaining_eur"], 0.0), 2),
                "car_status": a["status"],
                "next_step": next_step,
            }
    return result
