"""JARVIS alpha — CarPark per-car income & expenses lookup, batched by VIN.

    POST /api/integrations/business-control/carpark/finances  {vins:[...]}

Read-only, mirrors routes_facturare.py: reuses the BUSINESS CONTROL authorization
contract (a browser session cookie or alpha's Bearer access token bridged to
``current_user`` by app.py's ``_jwt_session_bridge``), gated on the existing
``business_control.access`` permission — not partitioned by the company tenant
model, the permission grant is the gate.

Expenses = acquisition (``net_buy`` → NET EUR) + operational costs
(``carpark_vehicle_costs``, EUR). Income = the car's sale (``sale_price``, EUR) +
additional revenues (``carpark_vehicle_revenues``, EUR). All amounts EUR.

Hosts the pure builders the route composes (``_build_result``,
``_build_results``), kept free of Flask/DB so they unit-test in isolation.
"""
from flask import jsonify, request
from flask_login import current_user

from core.integrations import integrations_bp
from core.integrations.routes import _has_business_control_access, _audit
from core.integrations.carpark_finance_lookup_repository import CarparkFinanceLookupRepository
from core.utils.api_helpers import error_response, RateLimiter
from carpark.money import net_buy

# Defense-in-depth throttle (per authenticated principal), mirroring the
# business-control endpoints' own limiter.
_rate_limiter = RateLimiter()
_RATE_MAX_REQUESTS = 120
_RATE_WINDOW_SECONDS = 60
_MAX_VINS = 1000

_repo = CarparkFinanceLookupRepository()


def _round(value) -> float:
    return round(float(value or 0), 2)


def _by_type(rows: list, type_key: str) -> dict:
    """Collapse per-type total rows ({<type_key>, total_eur}) into {type: eur}."""
    return {r[type_key]: _round(r.get("total_eur")) for r in rows}


def _build_result(vehicle: dict, cost_rows: list, revenue_rows: list) -> dict:
    """One car's income/expenses payload from its vehicle row + per-type cost and
    revenue totals (already summed to EUR by the repo). Acquisition uses net_buy."""
    acquisition_eur = _round(net_buy(vehicle))
    costs_by_type = _by_type(cost_rows, "cost_type")
    costs_eur = _round(sum(costs_by_type.values()))

    # The car's sale can be recorded BOTH on v.sale_price AND as a
    # revenue_type='sale' row — count it once. v.sale_price is authoritative;
    # the 'sale' revenue rows are excluded from the additional-revenue breakdown
    # (and only used as a fallback sale figure when v.sale_price is absent).
    sale_revenue_rows = [r for r in revenue_rows if r.get("revenue_type") == "sale"]
    other_revenue_rows = [r for r in revenue_rows if r.get("revenue_type") != "sale"]
    revenues_by_type = _by_type(other_revenue_rows, "revenue_type")
    revenues_eur = _round(sum(revenues_by_type.values()))

    sale_price = vehicle.get("sale_price")
    if sale_price is not None:
        sale_eur = _round(sale_price)
    else:
        sale_from_revenue = _round(sum(_round(r.get("total_eur")) for r in sale_revenue_rows))
        sale_eur = sale_from_revenue if sale_from_revenue > 0 else None

    expenses_total = _round(acquisition_eur + costs_eur)
    income_total = _round((sale_eur or 0) + revenues_eur)
    return {
        "vin": vehicle.get("vin"),
        "nr_stoc": vehicle.get("nr_stoc"),
        "company_id": vehicle.get("company_id"),
        "currency": "EUR",
        "expenses": {
            "acquisition_eur": acquisition_eur,
            "costs_eur": costs_eur,
            "costs_by_type": costs_by_type,
            "total_eur": expenses_total,
        },
        "income": {
            "sale_eur": sale_eur,
            "sale_date": vehicle.get("sale_date"),
            "revenues_eur": revenues_eur,
            "revenues_by_type": revenues_by_type,
            "total_eur": income_total,
        },
        "profit_eur": _round(income_total - expenses_total),
    }


def _build_results(vin_inputs: list, vehicles: list, costs_by_vid: dict, revenues_by_vid: dict):
    """Group repo data into the JSON-ready response. Input VINs are trimmed,
    upper-cased, deduped, and kept in order; matched to vehicles case-insensitively.
    Returns ``(results, not_found)`` where not_found are input VINs with no vehicle."""
    seen = set()
    vins = []
    for raw in vin_inputs:
        if not raw:
            continue
        v = raw.strip().upper()
        if v and v not in seen:
            seen.add(v)
            vins.append(v)

    by_vin = {(veh.get("vin") or "").strip().upper(): veh for veh in vehicles}

    results, not_found = [], []
    for v in vins:
        veh = by_vin.get(v)
        if not veh:
            not_found.append(v)
            continue
        vid = veh.get("id")
        results.append(_build_result(veh, costs_by_vid.get(vid, []), revenues_by_vid.get(vid, [])))
    return results, not_found


# ── Route ──────────────────────────────────────────────────────────────────────

@integrations_bp.route('/api/integrations/business-control/carpark/finances', methods=['POST'])
def carpark_finances_lookup():
    """Batch per-car income & expenses lookup by VIN. Same auth/permission gate as
    the business-control endpoints (session cookie or alpha's Bearer token +
    ``business_control.access``)."""
    if not current_user.is_authenticated:
        return error_response('Authentication required', 401)

    allowed, retry_after = _rate_limiter.is_allowed(
        f'bc:carpark_finances:{current_user.id}',
        max_requests=_RATE_MAX_REQUESTS, window_seconds=_RATE_WINDOW_SECONDS)
    if not allowed:
        resp, code = error_response('Too many requests', 429)
        resp.headers['Retry-After'] = str(retry_after)
        return resp, code

    if not getattr(current_user, 'is_active', False) or not _has_business_control_access(current_user):
        return error_response('Permission denied', 403)

    data = request.get_json(silent=True) or {}
    vins = data.get('vins')
    if not isinstance(vins, list) or not vins:
        return error_response('vins must be a non-empty list', 400)
    if len(vins) > _MAX_VINS:
        return error_response(f'vins exceeds the {_MAX_VINS}-item limit', 400)
    if not all(isinstance(v, str) for v in vins):
        return error_response('vins must be a list of strings', 400)

    vehicles = _repo.by_vins(vins)
    vehicle_ids = [v['id'] for v in vehicles]
    costs_by_vid, revenues_by_vid = {}, {}
    for row in _repo.cost_totals_by_type(vehicle_ids):
        costs_by_vid.setdefault(row['vehicle_id'], []).append(row)
    for row in _repo.revenue_totals_by_type(vehicle_ids):
        revenues_by_vid.setdefault(row['vehicle_id'], []).append(row)

    results, not_found = _build_results(vins, vehicles, costs_by_vid, revenues_by_vid)
    _audit('business_control.carpark_finances_lookup', current_user, f'{len(vins)} vins', True)
    return jsonify({'success': True, 'results': results, 'not_found': not_found})
