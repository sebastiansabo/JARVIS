# CarPark income/expenses integration endpoint (for jarvis-alpha) — Design

**Date:** 2026-12-03
**Status:** Proposed (short design, small change)

## Intent / Why
jarvis-alpha needs a car's income and expenses from JARVIS. Expose it the same way
`facturare` exposes invoice data to alpha: a read-only PULL endpoint on the
`integrations_bp` surface, authenticated with the existing business-control contract
(mobile JWT / session + `business_control.access` permission) — no new secret.

## Goals
- `POST /api/integrations/business-control/carpark/finances` — batch, keyed by **VIN**.
- Per car: **totals + breakdown by type** for income and expenses, canonical **EUR**.
- Reuse existing cost/revenue aggregation + `money.py` FX; no new SQL semantics.
- Same auth, rate-limit, and audit as `routes_facturare.py`.

## Non-goals
- No push/webhook, no schedule, no watermark (facturare is pure on-demand pull).
- No new secret/HMAC (reuse the JWT + `business_control.access` gate).
- No line-item detail in v1 (totals + by-type only, per decision).

## The data (what counts as income / expenses)
- **Expenses** = acquisition (`net_buy(vehicle)` → NET EUR, from `carpark.money`) **+**
  operational costs (`carpark_vehicle_costs`, EUR via `COST_EUR_SQL`), grouped by `cost_type`.
- **Income** = the car's sale (`v.sale_price`, treated EUR as the Dispo margin does) **+**
  additional revenues (`carpark_vehicle_revenues`, EUR via `REVENUE_EUR_SQL`), grouped by `revenue_type`.
- **profit_eur** = income.total_eur − expenses.total_eur.
- Note: this is a superset of `VehicleService.get_profitability`, which omits `sale_price`.

## Request
```json
{ "vins": ["WP1ZZZ9YZKDA61517", "..."] }
```
Non-empty list of strings, max 1000 (mirrors facturare `_MAX_ORDERS`); VINs trimmed + upper-cased for matching (VIN is stored upper-case, UNIQUE).

## Response
```json
{
  "success": true,
  "results": [
    {
      "vin": "WP1ZZZ9YZKDA61517",
      "nr_stoc": "GW2436",
      "company_id": 11,
      "currency": "EUR",
      "expenses": {
        "acquisition_eur": 48000.0,
        "costs_eur": 2150.0,
        "costs_by_type": { "repair": 1200.0, "insurance": 950.0 },
        "total_eur": 50150.0
      },
      "income": {
        "sale_eur": 61000.0,
        "sale_date": "2026-10-14",
        "revenues_eur": 800.0,
        "revenues_by_type": { "rental": 800.0 },
        "total_eur": 61800.0
      },
      "profit_eur": 11650.0
    }
  ],
  "not_found": ["<vin not matched>"]
}
```
Unsold car → `sale_eur: null`, `sale_date: null`; no costs/revenues → empty `by_type` + `0.0` totals.

## Auth / scope (same as facturare)
- Mobile **JWT Bearer** (bridged by `_jwt_session_bridge`) or session cookie.
- Gate: `current_user` authenticated + active + `business_control.access` (`permissions_v2`), else 401/403.
- Per-user rate limit (120/60s, own bucket key) → 429; audit each call to `user_events` via `_audit`.
- **Cross-company** (like facturare's cross-order lookup): `business_control.access` is the authorization; any matched VIN is returned regardless of company. (Flagged so it's a conscious choice, not an oversight.)

## Approach (chosen) — mirror `routes_facturare.py` exactly
New `jarvis/core/integrations/routes_carpark.py` imported at the bottom of
`core/integrations/__init__.py`. A read-only `CarparkFinanceLookupRepository`
(batch VIN→vehicle rows + batched cost/revenue totals, reusing
`CostRepository.get_totals_batch` and the `money.py` EUR SQL). Pure, DB-free builder
functions (`_build_result`, `_build_results`) take plain dicts so they unit-test
without Flask/DB — exactly the facturare split.

*Rejected:* adding this under `carpark/routes/` — facturare deliberately keeps the
external surface on `integrations_bp` (shared auth/audit/permission gate), and we
want the identical contract.

## Testing
- Pure builders: income/expense totals, by-type grouping, unsold car (sale null),
  EUR conversion of a RON cost/revenue, empty car (all zeros).
- Route: 401 unauthenticated, 403 without `business_control.access`, happy-path batch
  with found + not_found, request validation (empty/oversized/non-string list).
  Mirror `jarvis/tests/integrations/test_facturare_route.py` + `test_facturare_builders.py`.

## Left to builder
- Whether to add a batched revenue-totals repo method or reuse a per-VIN loop (perf is
  trivial at ≤1000 cars; batch if a `get_totals_batch` twin is cheap to add).
- Exact permission key if `business_control.access` needs a CarPark-specific sibling
  (default: reuse `business_control.access`, same as facturare).
