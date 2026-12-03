# Fișa mașinii (JARVIS Parc vehicle detail) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Parc `/app/service/parc/:id` placeholder with a real tabbed "Fișa mașinii" — identity header + Istoric / Task-uri / Checklist / Îngrijire from logistics tables, plus read-only Costuri / Documente reused from CarPark by VIN.

**Architecture:** One company-scoped aggregate endpoint `GET /api/logistics/vehicles/<id>` backed by a `vehicle_detail` service that assembles sections from existing logistics repos and (by exact VIN, any company) CarPark cost/document repos; a React tabbed page consumes it. CarPark/Spaces reads degrade gracefully inside their own section.

**Tech Stack:** Flask blueprint + psycopg2 `BaseRepository`; React + TanStack Query + shadcn Tabs; `core.services.spaces_service` presign via `carpark/services/photo_urls`.

**Spec:** `docs/superpowers/specs/2026-12-03-jarvis-parc-fisa-masinii-design.md`

## Global Constraints

- Tests run via `venv/bin/python -m pytest` from `jarvis/` (bare python3 → circular import). Real-DB tests need `DATABASE_URL=postgresql://localhost/defaultdb`.
- Tenant scope resolved server-side via `get_actable_company_ids(user_id)` (`core.organization.manager_utils`); Admin = `can_access_settings`. Reuse the exact pattern in `logistics/routes/vehicles.py::_acting_company_id`.
- `BaseRepository.query_*` returns ISO-string dates + float amounts (`dict_from_row`), not `date`/`Decimal` — do not call `.isoformat()` on them.
- CarPark cost/document match: **exact, non-empty VIN, any company** (owner-approved). Never a fuzzy/partial match.
- Logistics may **read** CarPark; never **write** it.
- Frontend file refs use markdown links; Romanian UI copy.

## Review Focus

- **CarPark/Spaces read failure** (car not in CarPark, repo raises, presign throws) → Costuri/Documente return an empty/`matched:false` section, the core Fișa still renders; never a 500 for the whole endpoint. *(Task 2)*
- **VIN null/blank** (pre-Recepție) → `carpark.matched = false`, no CarPark query attempted, empty state. *(Task 2)*
- **Cross-company vehicle id** → a non-admin requesting a car outside their actable set gets **403**, not the car. *(Task 3)*
- **Unknown / non-numeric id** → **404** (numeric route converter handles non-numeric). *(Task 3)*
- **Document `file_url` already an http(s) link** (Drive) vs a private Spaces key → `public_photo_url` passes http(s) through unchanged, presigns bare keys; links never double-signed or broken. *(Task 2)*

---

### Task 1: Core aggregate service (logistics sections)

**Files:**
- Create: `jarvis/logistics/services/vehicle_detail.py`
- Test: `jarvis/tests/logistics/test_vehicle_detail.py`

**Interfaces:**
- Consumes: `LogisticsVehicleRepository.get_vehicle_by_id(id)->dict|None`; `HistoryRepository.list_history_for_vehicle(id)->list`; `TaskRepository.list_tasks({'vehicle_id':id})->list`; `ChecklistRepository.get(company_id, destinatie)->dict|None`; `LocationRepository.get_location_by_id(id)`, `PositionRepository.get_position_by_id(id)`.
- Produces: `build_core_detail(vehicle_id: int) -> dict | None` returning
  `{vehicle:{...row, location_name, position_code}, history:list, tasks:list, checklist:{destinatie, items:list}|None, care:list}` where `care` = tasks with `type == 'Îngrijire'`. Returns `None` when the vehicle doesn't exist. (Extended with a `carpark` key in Task 2.)

- [ ] **Step 1: Write the failing test** `test_vehicle_detail.py` using the real-DB fixtures from `test_tenant_scope.py` (sentinel company `990002`, `logistics_cleanup`): seed a vehicle (with a `location_id`/`position_id`), a history row, two tasks (one `type='Îngrijire'`), and a checklist for its `destinatie`. Assert `build_core_detail(vid)` returns the vehicle with `location_name`/`position_code` resolved, `history` non-empty, `tasks` len 2, `care` len 1 (only the Îngrijire task), `checklist['items']` from the template; and `build_core_detail(<missing id>) is None`.
- [ ] **Step 2: Run test to verify it fails** — `DATABASE_URL=postgresql://localhost/defaultdb ../venv/bin/python -m pytest tests/logistics/test_vehicle_detail.py -v`. Expected: FAIL (module/function missing).
- [ ] **Step 3: Implement `build_core_detail(vehicle_id)` in `services/vehicle_detail.py`** — fetch vehicle; if `None` return `None`; look up location/position names (guard null ids); `tasks = list_tasks({'vehicle_id': id})`, `care = [t for t in tasks if t['type']=='Îngrijire']`; `checklist = ChecklistRepository().get(vehicle['company_id'], vehicle['destinatie'])`. Instantiate repos at call time (module-level is fine). Do not reformat dates.
- [ ] **Step 4: Run test to verify it passes.**
- [ ] **Step 5: Commit** — `feat(logistics): vehicle_detail core aggregator (identity/history/tasks/checklist/îngrijire)`.

---

### Task 2: CarPark costs + documents by VIN

**Files:**
- Modify: `jarvis/logistics/services/vehicle_detail.py`
- Test: `jarvis/tests/logistics/test_vehicle_detail.py`

**Interfaces:**
- Consumes: CarPark `VehicleRepository.get_by_vin(vin)->dict|None`; `CostLineRepository.get_lines_by_vehicle(vehicle_id)->list` + `get_costs_by_line(line_id)->list`; `DocumentRepository.list_for_vehicle(vehicle_id)->list`; `carpark/services/photo_urls.public_photo_url(ref)->str`.
- Produces: `build_vehicle_detail(vehicle_id) -> dict | None` = `build_core_detail(...)` plus a `carpark` key: `{matched:bool, vin:str|None, costs:list, documents:list}`. Each document's `file_url` is presigned. On any CarPark/Spaces error or missing VIN/vehicle → `{matched:False, vin, costs:[], documents:[]}`.

- [ ] **Step 1: Write the failing tests** (add to `test_vehicle_detail.py`):
  - `test_carpark_section_empty_when_vin_null`: vehicle with `vin=None` → `detail['carpark']['matched'] is False`, `costs==[]`, `documents==[]`.
  - `test_carpark_costs_and_docs_matched_by_vin`: seed a `carpark_vehicles` row (sentinel VIN) + one cost line + **two** documents — one with a private Spaces key in `file_url`, one with an `https://…` Drive link; seed a logistics vehicle with the **same** VIN; assert `carpark['matched'] is True`, `costs` non-empty, the Spaces-key doc's `file_url` became a presigned/absolute URL, and the `https://…` doc's `file_url` is passed through **unchanged** (no double-signing). (Clean up the carpark rows in the fixture teardown.)
  - `test_carpark_section_degrades_on_error`: monkeypatch `get_by_vin` to raise → `carpark['matched'] is False` and the core keys (`vehicle`,`history`) are still present (no exception).
- [ ] **Step 2: Run tests to verify they fail.**
- [ ] **Step 3: Implement `build_vehicle_detail`** wrapping `build_core_detail`: if detail is `None` return `None`; read `vin = vehicle['vin']`; if falsy → empty carpark section; else `try:` match `get_by_vin(vin)`, gather cost lines (+ their costs via `get_costs_by_line`), documents via `list_for_vehicle`, presign each `file_url` with `public_photo_url`; `except Exception: log + matched=False`. Keep all CarPark imports inside the function to avoid import-time coupling.
- [ ] **Step 4: Run tests to verify they pass.**
- [ ] **Step 5: Commit** — `feat(logistics): Fișa Costuri+Documente reused from CarPark by VIN (read-only, graceful-degrade)`.

---

### Task 3: Detail route + company scope guard

**Files:**
- Modify: `jarvis/logistics/routes/vehicles.py`
- Test: `jarvis/tests/logistics/test_vehicle_detail.py`

**Interfaces:**
- Consumes: `build_vehicle_detail(id)`; existing `get_actable_company_ids`, `current_user`.
- Produces: `GET /api/logistics/vehicles/<int:vehicle_id>` → `200 {detail}` | `403` (vehicle's `company_id` not readable by caller) | `404` (no vehicle). Add a module helper `_can_read_company(company_id) -> bool` (Admin via `can_access_settings` → True; else `company_id in get_actable_company_ids(current_user.id)` or `== current_user.company_id`). Reuse in `_acting_company_id` is optional; do not change existing routes' behavior.

- [ ] **Step 1: Write the failing Flask tests** (mirror the route tests in `test_tenant_scope.py`: `app` fixture registering `logistics_bp`, `_FakeUser`, `monkeypatch` `current_user` + `get_actable_company_ids`):
  - admin gets `200` and a payload with `vehicle`/`carpark` keys for a seeded car;
  - non-admin in company A requesting company B's car id → `403`;
  - any user requesting a missing id → `404`.
- [ ] **Step 2: Run tests to verify they fail.**
- [ ] **Step 3: Implement the route + `_can_read_company`** in `routes/vehicles.py`: load vehicle via `build_vehicle_detail`; if `None` → 404; if `not _can_read_company(detail['vehicle']['company_id'])` → 403 (abort make_response json, matching `_acting_company_id`'s style); else `jsonify(detail), 200`. `@login_required @logistics_required`.
- [ ] **Step 4: Run tests to verify they pass**, then the full file: `... pytest tests/logistics/test_vehicle_detail.py tests/logistics/test_tenant_scope.py -v`.
- [ ] **Step 5: Commit** — `feat(logistics): GET /api/logistics/vehicles/<id> detail route (company-scoped 403/404)`.

---

### Task 4: Frontend API client + Istoric formatting helpers

**Files:**
- Modify: `jarvis/frontend/src/api/logistics.ts`
- Create: `jarvis/frontend/src/pages/Logistics/VehicleDetail.helpers.ts`
- Test: `jarvis/frontend/src/pages/Logistics/VehicleDetail.helpers.test.ts`

**Interfaces:**
- Produces: `logisticsApi.getVehicleDetail(id: number)` → `Promise<VehicleDetail>` (GET `/api/logistics/vehicles/${id}`, same fetch-client pattern as the other `logisticsApi` methods). Helpers: `historyEventLabel(eventType: string): string` (RO label map over the 7 types `created|eta_updated|eta_no_open_task|intake_backfill|task_moved|reception_confirmed|care_measured`, unknown → the raw type); `formatHistoryDiff(old: unknown, nw: unknown): string` (compact `"x → y"`; empty/null handled).
- Consumes: `VehicleDetail` TS type mirroring the Task 2/3 payload (vehicle, history[], tasks[], checklist, care[], carpark).

- [ ] **Step 1: Write failing vitest** `VehicleDetail.helpers.test.ts`: `historyEventLabel('reception_confirmed')` === `'Recepție confirmată'` (and each of the 7 mapped), unknown passes through; `formatHistoryDiff('În tranzit','În stoc')` === `'În tranzit → În stoc'`, and null/empty inputs don't throw.
- [ ] **Step 2: Run to verify it fails** — `cd jarvis/frontend && npx vitest run src/pages/Logistics/VehicleDetail.helpers.test.ts`.
- [ ] **Step 3: Implement the helpers + `getVehicleDetail` + `VehicleDetail` type.** Pick the Romanian labels from the spec's section names (e.g. `created→'Creat'`, `eta_updated→'ETA actualizat'`, `eta_no_open_task→'ETA (fără task)'`, `intake_backfill→'Completare intake'`, `task_moved→'Task mutat'`, `reception_confirmed→'Recepție confirmată'`, `care_measured→'Îngrijire măsurată'`).
- [ ] **Step 4: Run to verify it passes.**
- [ ] **Step 5: Commit** — `feat(logistics): Fișă API client + Istoric label/diff helpers`.

---

### Task 5: VehicleDetail tabbed page

**Files:**
- Modify: `jarvis/frontend/src/pages/Logistics/VehicleDetail.tsx` (replace placeholder body)
- Test: `jarvis/frontend/src/pages/Logistics/VehicleDetail.test.tsx`

**Interfaces:**
- Consumes: `logisticsApi.getVehicleDetail`, the helpers from Task 4, `useParams` id, shadcn `Tabs`/`TabsTrigger` (mirror `pages/CarPark/Detail.tsx`), existing `PageHeader`/`Button`.
- Produces: a page with the identity header (model · plate, status badges `etapa_parc`/`predare`/`destinatie`, VIN · order_ref · location/bay · sosit) and six tabs **Istoric · Task-uri · Checklist · Îngrijire · Costuri · Documente**; each tab renders its section or an empty state; Costuri/Documente show "VIN neconfirmat"/"Fără date CarPark" when `carpark.matched` is false; Documente links open the presigned `file_url`. Keep the existing "← Înapoi la Parc" `navigate(-1)` back behavior.

- [ ] **Step 1: Write failing vitest** `VehicleDetail.test.tsx`: mock `logisticsApi.getVehicleDetail` to resolve a fixture (VIN matched, 1 cost, 1 document, 1 history, 1 care task); render inside a router at `/app/service/parc/5` with a QueryClient; assert the identity (model/plate) shows, the Istoric label (`'Recepție confirmată'`) shows, and switching to the Documente tab shows the document title with an anchor to its `file_url`. A second case: `carpark.matched=false` → Costuri tab shows the empty state.
- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement the page** — replace the placeholder; `useQuery(['logistics','vehicle',id], () => getVehicleDetail(id))`; loading/empty guards; identity header; `Tabs` with the six sections; Istoric rows use `historyEventLabel`+`formatHistoryDiff`; Costuri lists cost lines (amounts as-is), Documente lists `carpark.documents` as links. Mirror layout/spacing from `CarPark/Detail.tsx`.
- [ ] **Step 4: Run to verify it passes**, then `npx vitest run src/pages/Logistics/` and `npm run build` (tsc) clean.
- [ ] **Step 5: Commit** — `feat(logistics): Fișa mașinii tabbed detail page (replaces placeholder)`.

---

## Notes carried from the design (settled calls)

- **Istoric** is rendered from the real 7 event types; no new history events are written. Actor shown as stored (numeric-user → name resolution is a later nicety, out of scope).
- **Checklist** renders the destination template as a reference list, not per-car completion.
- **Îngrijire** shows existing `type='Îngrijire'` tasks + empty state; no care-task auto-generation this phase.
- **Costuri/Documente** are read-only CarPark data matched by exact VIN across any company.
