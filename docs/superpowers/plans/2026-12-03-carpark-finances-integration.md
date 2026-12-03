# CarPark finances integration endpoint — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose each car's income (sale + revenues) and expenses (acquisition + costs), batched by VIN, to jarvis-alpha via a read-only endpoint that mirrors the facturare integration exactly.

**Architecture:** New `routes_carpark.py` + `carpark_finance_lookup_repository.py` on the existing `integrations_bp` surface. Same auth as facturare (mobile JWT / session + `business_control.access`), same rate-limit + audit. Pure DB-free builders compose the response; a read-only repo does the batched SQL; EUR via `carpark.money`.

**Tech Stack:** Flask, psycopg2 (BaseRepository), pytest.

**Spec:** `docs/superpowers/specs/2026-12-03-carpark-finances-integration-design.md`

## Global Constraints
- Endpoint: `POST /api/integrations/business-control/carpark/finances`; request `{"vins": [str,...]}`, max **1000**, non-empty, all strings (mirror facturare `_MAX_ORDERS`).
- Auth gate order mirrors `routes_facturare.py`: unauth→401, rate-limit(120/60s, key `bc:carpark_finances:{id}`)→429, not active or not `_has_business_control_access`→403.
- All money in the response is **EUR** floats. Costs/revenues convert via `COST_EUR_SQL`/`REVENUE_EUR_SQL`; acquisition via `carpark.money.net_buy`. `sale_price` is treated as EUR (same as the Dispo margin `v.sale_price - NET_BUY_SQL`).
- VIN matching is case-insensitive on the stored upper-case VIN; soft-deleted vehicles (`deleted_at IS NULL`) excluded.
- Cross-company (any matched VIN returned) — `business_control.access` is the authorization, per facturare.
- Test files start with `import os; os.environ.setdefault('DATABASE_URL', ...)` then `import database` BEFORE importing `core.integrations` (the documented core.* cold-import prime — see test_facturare_route.py:7-9).
- Tests run via the repo venv: `venv/bin/python3 -m pytest <path> -q` (bare python3 breaks on circular import).

## Review Focus
- **VIN not found** → goes to `not_found[]`, never a partial/`None` result row. (Task 1 `_build_results` test.)
- **Unsold car** (`sale_price` NULL) → `income.sale_eur: null`, `sale_date: null`, income total = revenues only. (Task 1 test.)
- **Car with zero costs and zero revenues** → empty `by_type` maps, `0.0` totals, `profit_eur` = −acquisition. (Task 1 test.)
- **Legacy `acquisition_currency='RON'` vehicle** → acquisition_eur uses `net_buy`'s RON branch (net_lei/kurs), not raw. (Task 1 test via `net_buy`.)
- **Duplicate / mixed-case VINs in the request** → deduped, each returned once, matched case-insensitively. (Task 1 `_build_results` test.)

---

### Task 1: Pure builders + tests

**Files:**
- Create: `jarvis/core/integrations/routes_carpark.py` (builders only this task; route added in Task 3)
- Test: `jarvis/tests/integrations/test_carpark_finance_builders.py`

**Interfaces:**
- Produces:
  - `_build_result(vehicle: dict, cost_rows: list[dict], revenue_rows: list[dict]) -> dict` — one car's payload (shape below). `cost_rows` items: `{cost_type, total_eur}`; `revenue_rows` items: `{revenue_type, total_eur}`. Uses `carpark.money.net_buy(vehicle)` for `acquisition_eur`.
  - `_build_results(vin_inputs: list[str], vehicles: list[dict], costs_by_vid: dict[int,list], revenues_by_vid: dict[int,list]) -> tuple[list, list]` — returns `(results, not_found)`. Dedupes/strips/upper-cases `vin_inputs` preserving order; matches each to a vehicle by upper-case VIN; unmatched → `not_found`.

  Result shape:
  ```python
  {"vin","nr_stoc","company_id","currency":"EUR",
   "expenses":{"acquisition_eur","costs_eur","costs_by_type":{type:eur},"total_eur"},
   "income":{"sale_eur","sale_date","revenues_eur","revenues_by_type":{type:eur},"total_eur"},
   "profit_eur"}
  ```
  `total_eur(expenses)=acquisition_eur+costs_eur`; `total_eur(income)=(sale_eur or 0)+revenues_eur`; `profit_eur=income.total−expenses.total`.

- [ ] **Step 1: Write failing tests**

```python
from core.integrations.routes_carpark import _build_result, _build_results

VEH = {"id":1,"vin":"WP1ZZZ9YZKDA61517","nr_stoc":"GW2436","company_id":11,
       "sale_price":61000,"sale_date":"2026-10-14","acquisition_currency":"EUR",
       "purchase_price_net":48000,"purchase_vat_rate":21}

def test_build_result_totals_and_breakdown():
    r = _build_result(VEH, [{"cost_type":"repair","total_eur":1200.0},
                            {"cost_type":"insurance","total_eur":950.0}],
                           [{"revenue_type":"rental","total_eur":800.0}])
    assert r["expenses"]["acquisition_eur"] == 48000.0
    assert r["expenses"]["costs_by_type"] == {"repair":1200.0,"insurance":950.0}
    assert r["expenses"]["total_eur"] == 50150.0
    assert r["income"]["sale_eur"] == 61000.0
    assert r["income"]["revenues_by_type"] == {"rental":800.0}
    assert r["income"]["total_eur"] == 61800.0
    assert r["profit_eur"] == 11650.0

def test_unsold_car_sale_null():
    r = _build_result({**VEH,"sale_price":None,"sale_date":None}, [], [])
    assert r["income"]["sale_eur"] is None and r["income"]["total_eur"] == 0.0
    assert r["expenses"]["costs_by_type"] == {} and r["profit_eur"] == -48000.0

def test_ron_legacy_acquisition_uses_net_buy():
    v = {**VEH,"acquisition_currency":"RON","acquisition_price":200000,
         "acquisition_exchange_rate":5.0,"purchase_price_net":None}
    assert _build_result(v, [], [])["expenses"]["acquisition_eur"] == 40000.0

def test_build_results_not_found_dedup_and_case():
    vehicles = [VEH]
    results, nf = _build_results(["wp1zzz9yzkda61517"," WP1ZZZ9YZKDA61517 ","UNKNOWNVIN0000001"],
                                 vehicles, {1:[]}, {1:[]})
    assert len(results) == 1 and results[0]["vin"] == "WP1ZZZ9YZKDA61517"
    assert nf == ["UNKNOWNVIN0000001"]
```

- [ ] **Step 2: Run → FAIL** (`venv/bin/python3 -m pytest jarvis/tests/integrations/test_carpark_finance_builders.py -q`) — import error.
- [ ] **Step 3: Implement `_build_result` + `_build_results`** in `routes_carpark.py` per Interfaces. Import `net_buy` from `carpark.money`. Float-coerce all amounts; round to 2 decimals.
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** (`git add jarvis/core/integrations/routes_carpark.py jarvis/tests/integrations/test_carpark_finance_builders.py`).

---

### Task 2: Read-only lookup repository

**Files:**
- Create: `jarvis/core/integrations/carpark_finance_lookup_repository.py`

**Interfaces:**
- Produces `CarparkFinanceLookupRepository(BaseRepository)` with:
  - `by_vins(vins: list[str]) -> list[dict]` — vehicle rows matched on `UPPER(vin) = ANY(upper-cased, trimmed vins)`, `deleted_at IS NULL`. SELECT: `id, vin, nr_stoc, company_id, sale_price, sale_date, sale_type, acquisition_currency, acquisition_price, acquisition_exchange_rate, purchase_price_net, purchase_vat_rate`.
  - `cost_totals_by_type(vehicle_ids: list[int]) -> list[dict]` — `{vehicle_id, cost_type, total_eur}` via `SELECT vehicle_id, cost_type, SUM({COST_EUR_SQL}) AS total_eur FROM carpark_vehicle_costs WHERE vehicle_id = ANY(%s) GROUP BY vehicle_id, cost_type`.
  - `revenue_totals_by_type(vehicle_ids: list[int]) -> list[dict]` — same over `carpark_vehicle_revenues` with `revenue_type` + `REVENUE_EUR_SQL`.
  - All return `[]` for empty input. Import `COST_EUR_SQL, REVENUE_EUR_SQL` from `carpark.money`.

- [ ] **Step 1: Implement the repo** (thin SQL, mirrors `facturare_lookup_repository.py` style: guard empty, `query_all(...) or []`). No unit test — covered by Task 3's monkeypatched route test + Task 4 live smoke (same as the facturare repo).
- [ ] **Step 2: Import sanity** — `venv/bin/python3 -c "import database; from core.integrations.carpark_finance_lookup_repository import CarparkFinanceLookupRepository; print('ok')"` → `ok`.
- [ ] **Step 3: Commit.**

---

### Task 3: Route + blueprint registration + route tests

**Files:**
- Modify: `jarvis/core/integrations/routes_carpark.py` (add the route)
- Modify: `jarvis/core/integrations/__init__.py` (import `routes_carpark`)
- Test: `jarvis/tests/integrations/test_carpark_finance_route.py`

**Interfaces:**
- Consumes: Task 1 builders, Task 2 repo, `_has_business_control_access`/`_audit` (from `core.integrations.routes`), `error_response`/`RateLimiter` (from `core.utils.api_helpers`).
- Produces: `POST /api/integrations/business-control/carpark/finances` → `{"success":true,"results":[...],"not_found":[...]}`.

- [ ] **Step 1: Write failing route tests** (mirror `test_facturare_route.py`: fresh Flask app + `integrations_bp`, `LOGIN_DISABLED`, monkeypatch `current_user`, `_has_business_control_access`, and `routes_carpark._repo`).

```python
URL = "/api/integrations/business-control/carpark/finances"
def test_requires_auth(client_unauth):   assert client_unauth.post(URL, json={"vins":["X"]}).status_code == 401
def test_forbidden(client_noperm):       assert client_noperm.post(URL, json={"vins":["X"]}).status_code == 403
def test_bad_body(client_ok):
    assert client_ok.post(URL, json={}).status_code == 400
    assert client_ok.post(URL, json={"vins":"X"}).status_code == 400
    assert client_ok.post(URL, json={"vins":[123]}).status_code == 400
def test_over_cap(client_ok):            assert client_ok.post(URL, json={"vins":[str(i) for i in range(1001)]}).status_code == 400
def test_happy_path(client_ok, monkeypatch):
    monkeypatch.setattr(routes_carpark._repo, "by_vins", lambda vins: [
        {"id":1,"vin":"WP1ZZZ9YZKDA61517","nr_stoc":"GW2436","company_id":11,"sale_price":61000,
         "sale_date":"2026-10-14","acquisition_currency":"EUR","purchase_price_net":48000,"purchase_vat_rate":21}])
    monkeypatch.setattr(routes_carpark._repo, "cost_totals_by_type", lambda ids: [{"vehicle_id":1,"cost_type":"repair","total_eur":1200.0}])
    monkeypatch.setattr(routes_carpark._repo, "revenue_totals_by_type", lambda ids: [{"vehicle_id":1,"revenue_type":"rental","total_eur":800.0}])
    body = client_ok.post(URL, json={"vins":["WP1ZZZ9YZKDA61517","NOPE0000000000001"]}).get_json()
    assert body["success"] is True
    r = body["results"][0]
    assert r["expenses"]["total_eur"] == 49200.0 and r["income"]["total_eur"] == 61800.0
    assert r["profit_eur"] == 12600.0
    assert body["not_found"] == ["NOPE0000000000001"]
```

- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement the route** in `routes_carpark.py`: auth/rate/perm gate (copy facturare's order), validate `vins`, `rows = _repo.by_vins(vins)`, build `vehicles`, collect ids, `costs_by_vid`/`revenues_by_vid` by grouping `_repo.cost_totals_by_type(ids)`/`revenue_totals_by_type(ids)`, `results, not_found = _build_results(vins, rows, costs_by_vid, revenues_by_vid)`, `_audit('business_control.carpark_finances_lookup', current_user, f'{len(vins)} vins', True)`, return envelope. Add `_repo = CarparkFinanceLookupRepository()` + rate-limiter constants at module top. Append `from core.integrations import routes_carpark  # noqa` to `__init__.py`.
- [ ] **Step 4: Run → PASS**; then full integrations suite `venv/bin/python3 -m pytest jarvis/tests/integrations -q` green.
- [ ] **Step 5: Commit.**

---

### Task 4: Live smoke against local DB

**Files:** none (scratch script ok under scratchpad).

- [ ] **Step 1:** With the local backend running (or a direct repo call), exercise `CarparkFinanceLookupRepository` end-to-end for a known local VIN and confirm a well-formed `{expenses, income, profit_eur}` comes back (non-crashing SQL, EUR numbers). Record the output in the ledger.
- [ ] **Step 2:** Confirm `py_compile jarvis/app.py` + the app boots with the new blueprint import (no circular-import regression).

---

## Self-Review notes
- Spec coverage: endpoint+auth (Task 3), VIN batch + not_found (Task 1/3), totals+by-type EUR (Task 1 + repo SQL Task 2), sale included in income (Task 1), cross-company (no company filter in `by_vins`). All mapped.
- Type consistency: `_build_result`/`_build_results`/`by_vins`/`cost_totals_by_type`/`revenue_totals_by_type`/`_repo` identical across tasks.
- Proportion: plan carries signatures, exact SQL columns, and test assertions; bodies left to the implementer. Builders are the only TDD-tested logic (repo is thin SQL, route is glue — both covered by the monkeypatched route test + live smoke, mirroring facturare).
