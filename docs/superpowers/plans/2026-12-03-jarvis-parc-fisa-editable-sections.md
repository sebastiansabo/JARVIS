# Editable Fișa sections (Îngrijire / Costuri / Documente) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Make the Fișa mașinii's Îngrijire / Costuri / Documente tabs writable — add/schedule a care task, add a cost, upload a document — into logistics-own tables, shown alongside the read-only CarPark data; writes strictly own-company.

**Architecture:** Îngrijire reuses `logistics_tasks` (extend `create_task_route` to forward status/due_at/measured_result). Costuri/Documente get new `logistics_vehicle_cost`/`_document` tables + repos + own-company-guarded routes; `build_vehicle_detail` grows `logistics_costs` / `logistics_documents` + a `can_write` flag. Documents upload to Spaces (orphan-safe), link-mode fallback when Spaces is disabled. React: each tab gets an add/upload affordance (only when `can_write`) + two sections (logistics editable vs CarPark read-only).

**Tech Stack:** Flask + psycopg2 `BaseRepository`; `core.services.spaces_service` + `carpark/services/photo_urls`; React + TanStack Query + shadcn.

**Spec:** `docs/superpowers/specs/2026-12-03-jarvis-parc-fisa-editable-sections-design.md`

## Global Constraints

- Tests via `DATABASE_URL=postgresql://localhost/defaultdb ../venv/bin/python -m pytest` (from `jarvis/`) and `npx vitest run`; prod build `npm run build` stays clean.
- **Writes strictly own-company**: `vehicle.company_id == current_user.company_id` else 403 (mirror `create_task_route`/`move_task_route`); never `_can_read_company`. Stamp `company_id = current_user.company_id`.
- New tables: FK `vehicle_id → logistics_vehicles(id) ON DELETE CASCADE`, index on `vehicle_id`, idempotent `CREATE TABLE IF NOT EXISTS` in `schema_logistics.py`.
- `dict_from_row` returns ISO-string dates + float amounts — no `.isoformat()`/`Decimal` assumptions.
- Spaces: `is_enabled()` gate; `upload(data, key, content_type, acl='private')`, `delete(key)`, presign via `public_photo_url`.
- Romanian UI copy; markdown file links.

## Review Focus

- **Cross-company write** (cost/document/îngrijire on another company's car) → **403**, never a write. *(Tasks 1, 4, 7)*
- **Îngrijire "Efectuat acum"** → task `status='Finalizat'` (no phantom open Kanban card); when `status` absent the schema default `'De făcut'` still applies. *(Task 1)*
- **Orphaned Spaces object**: document row insert fails after a successful upload → the uploaded key is `spaces_service.delete`d (best-effort), no leak. *(Task 7)*
- **Spaces disabled** → document upload with a `file` part returns a clear 400 (link-mode still works); mirrors CarPark. *(Task 7)*
- **Delete another company's cost/document** → 403 (own-company), row untouched. *(Tasks 4, 7)*

---

### Task 1: Îngrijire write (extend create_task) + `can_write` on the Fișa

**Files:**
- Modify: `jarvis/logistics/routes/tasks.py` (create_task_route payload)
- Modify: `jarvis/logistics/services/vehicle_detail.py` (+ `can_write` needs the caller; see Interfaces), `jarvis/logistics/routes/vehicles.py` (detail route passes `can_write`)
- Test: `jarvis/tests/logistics/test_vehicle_detail.py`, `jarvis/tests/logistics/test_care_write.py`

**Interfaces:**
- Produces: `POST /api/logistics/tasks` additionally forwards `status`, `measured_result` (and existing `due_at`) from the body **only when present** (absent `status` → schema default). `build_vehicle_detail(vehicle_id)` is unchanged; the **route** `get_vehicle_detail` adds `detail['can_write'] = (detail['vehicle']['company_id'] == current_user.company_id)` before returning (keep the service free of `current_user`).

- [ ] **Step 1: Write failing tests.**
  - `test_care_write.py` (Flask, mirror test_vehicle_detail route tests): POST `/api/logistics/tasks` `{vehicle_id, action:'12V', type:'Îngrijire', status:'Finalizat', measured_result:{value:12.6, unit:'V'}}` as own-company user → 201 and the persisted task has `status=='Finalizat'` and `measured_result=={'value':12.6,'unit':'V'}`; absent `status` → task status `'De făcut'`; a different-company user → 403.
  - In `test_vehicle_detail.py`: the detail route returns `can_write True` for an own-company user and `False` for an admin/actable viewer of a different-company car.
- [ ] **Step 2: Run to verify they fail** (route drops status/measured_result; no can_write).
- [ ] **Step 3: Implement.** In `create_task_route`, add `status`/`measured_result` to `data` **only when the body provides them** (so None never overrides the default); `due_at` already passes. In `get_vehicle_detail`, set `detail['can_write']` from `current_user.company_id`.
- [ ] **Step 4: Run to verify pass**, then the logistics route tests (`test_vehicle_detail.py test_tenant_scope.py test_care_write.py`).
- [ ] **Step 5: Commit** — `feat(logistics): forward status/measured_result on task create + can_write on Fișa`.

---

### Task 2: Îngrijire add dialog on the Fișa

**Files:**
- Modify: `jarvis/frontend/src/pages/Logistics/VehicleDetail.tsx`, `jarvis/frontend/src/api/logistics.ts` (VehicleDetail type gains `can_write`; `createCareTask` helper)
- Test: `jarvis/frontend/src/pages/Logistics/VehicleDetail.test.tsx`

**Interfaces:**
- Consumes: `logisticsApi.createCareTask(vehicleId, {action, mode:'done'|'schedule', measured?, dueAt?})` → POST `/api/logistics/tasks` with `type:'Îngrijire'`, and either `status:'Finalizat' + measured_result` (done) or `status:'De făcut' + due_at` (schedule). `data.can_write: boolean`.

- [ ] **Step 1: Write failing vitest**: with `can_write:true`, the Îngrijire tab shows an "Adaugă îngrijire" button; submitting *Efectuat acum* calls `createCareTask` with `mode:'done'` + the measured value; with `can_write:false` the button is absent.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** the dialog (mode toggle done/schedule; measured value+unit or date) + wire `createCareTask`; invalidate the `['logistics','vehicle',id]` query on success.
- [ ] **Step 4: Run vitest** `src/pages/Logistics/VehicleDetail.test.tsx` + `npm run build`.
- [ ] **Step 5: Commit** — `feat(logistics): Fișa Îngrijire add (log-now / schedule)`.

---

### Task 3: logistics_vehicle_costs schema + repository

**Files:**
- Modify: `jarvis/migrations/domains/schema_logistics.py`
- Create: `jarvis/logistics/repositories/cost_repository.py`
- Test: `jarvis/tests/logistics/test_vehicle_costs.py`

**Interfaces:**
- Produces: table `logistics_vehicle_costs` (per design). `LogisticsCostRepository`: `create(data)->dict`, `list_by_vehicle(vehicle_id)->list`, `get_by_id(id)->dict|None`, `delete(id)->int`. `COST_FIELDS` whitelist like the vehicle repo.

- [ ] **Step 1: Write failing test** (real DB, sentinel company): `create({vehicle_id, company_id, cost_type:'transport', amount:1500, currency:'EUR', description:'x'})` returns a row with a float `amount`; `list_by_vehicle` returns it; `delete(id)` removes it. (Reuse `logistics_cleanup` — costs cascade via the vehicle FK; seed a vehicle first.)
- [ ] **Step 2: Run to verify fail** (table/repo missing).
- [ ] **Step 3: Implement** the `CREATE TABLE IF NOT EXISTS logistics_vehicle_costs` block (+ `idx_lvcost_vehicle`) in `create_schema_logistics`, and the repository mirroring `vehicle_repository` conventions.
- [ ] **Step 4: Run to verify pass.**
- [ ] **Step 5: Commit** — `feat(logistics): logistics_vehicle_costs schema + repository`.

---

### Task 4: Cost routes + aggregate

**Files:**
- Create: `jarvis/logistics/routes/costs.py` (registered on `logistics_bp`); ensure imported by `logistics/routes/__init__.py` (or wherever routes load)
- Modify: `jarvis/logistics/services/vehicle_detail.py` (add `logistics_costs`)
- Test: `jarvis/tests/logistics/test_vehicle_costs.py`

**Interfaces:**
- Consumes: `LogisticsCostRepository`; the own-company guard + `_vehicle_repo` from `routes/vehicles.py` (import the guard helper or inline the same check).
- Produces: `POST /api/logistics/vehicles/<id>/costs {cost_type, amount, currency?, description?, incurred_on?}` → 201 (own-company) / 403 / 400; `DELETE /api/logistics/costs/<cost_id>` → 200 / 403 (cost's company ≠ caller) / 404. `build_vehicle_detail` returns `logistics_costs: [...]`.

- [ ] **Step 1: Write failing tests** (Flask + real DB): own-company POST → 201 + row persisted with caller's company_id; different-company user → 403; DELETE own cost → gone; DELETE another company's cost → 403; `build_vehicle_detail(id)['logistics_costs']` includes the created cost.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** the routes (own-company guard: load vehicle, `vehicle.company_id != current_user.company_id → 403`; stamp caller company) + add `logistics_costs = LogisticsCostRepository().list_by_vehicle(id)` to `build_core_detail`/`build_vehicle_detail`.
- [ ] **Step 4: Run to verify pass**, then the full logistics route suite.
- [ ] **Step 5: Commit** — `feat(logistics): Fișa Costuri add/delete routes + aggregate`.

---

### Task 5: Costuri Fișa section (frontend)

**Files:**
- Modify: `jarvis/frontend/src/pages/Logistics/VehicleDetail.tsx`, `jarvis/frontend/src/api/logistics.ts`
- Test: `jarvis/frontend/src/pages/Logistics/VehicleDetail.test.tsx`

**Interfaces:**
- Consumes: `logisticsApi.addCost(vehicleId, payload)`, `deleteCost(costId)`; `VehicleDetail` type gains `logistics_costs: FisaCostLine[]`.

- [ ] **Step 1: Write failing vitest**: the Costuri tab renders two sections — *Costuri logistică* (from `logistics_costs`, with a delete control when `can_write`) and *Costuri CarPark* (existing read-only). The "Adaugă cost" affordance shows only when `can_write`.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** the add-cost dialog + the two sections; invalidate the vehicle query on add/delete.
- [ ] **Step 4: Run vitest + `npm run build`.**
- [ ] **Step 5: Commit** — `feat(logistics): Fișa Costuri section (logistics-own + CarPark)`.

---

### Task 6: logistics_vehicle_documents schema + repository

**Files:**
- Modify: `jarvis/migrations/domains/schema_logistics.py`
- Create: `jarvis/logistics/repositories/document_repository.py`
- Test: `jarvis/tests/logistics/test_vehicle_documents.py`

**Interfaces:**
- Produces: table `logistics_vehicle_documents` (per design). `LogisticsDocumentRepository`: `create(data)->dict`, `list_by_vehicle(id)->list`, `get_by_id(id)->dict|None`, `delete(id)->int`.

- [ ] **Step 1: Write failing test** (real DB): create a doc row (`vehicle_id, company_id, document_type:'talon', title, file_url:'logistics/vehicles/1/x.pdf', mime_type`), list, delete.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** the table (+ `idx_lvdoc_vehicle`) + repository.
- [ ] **Step 4: Run to verify pass.**
- [ ] **Step 5: Commit** — `feat(logistics): logistics_vehicle_documents schema + repository`.

---

### Task 7: Document upload/delete routes + aggregate (Spaces, orphan-safe)

**Files:**
- Create: `jarvis/logistics/routes/documents.py`
- Modify: `jarvis/logistics/services/vehicle_detail.py` (add presigned `logistics_documents`)
- Test: `jarvis/tests/logistics/test_vehicle_documents.py`

**Interfaces:**
- Consumes: `LogisticsDocumentRepository`, `spaces_service.{is_enabled,upload,delete}`, `public_photo_url`, the own-company guard.
- Produces: `POST /api/logistics/vehicles/<id>/documents` — multipart (`file` part) → Spaces upload under `logistics/vehicles/<id>/<uuid>-<name>` + row; or link mode (`file_url` in JSON) + row; own-company 403; if Spaces disabled and a file is sent → 400. `DELETE /api/logistics/documents/<doc_id>` → 200/403/404. `build_vehicle_detail` returns `logistics_documents` with each `file_url` presigned.

- [ ] **Step 1: Write failing tests** (Flask + real DB, monkeypatch `spaces_service`):
  - link mode: POST `{document_type, title, file_url:'https://…'}` → 201, row persisted; aggregate `logistics_documents[0].file_url` passed through unchanged.
  - upload mode: monkeypatch `spaces_service.is_enabled→True`, `upload→key`; POST multipart `file` → 201, row's `file_url` is the returned key.
  - orphan-safe: monkeypatch `upload→key` but force the repo `create` to raise → the route calls `spaces_service.delete(key)` and returns 500/400 (assert delete called, no row).
  - different-company user → 403; DELETE another company's doc → 403.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** the routes (own-company guard; multipart vs link; `try: create except: delete+raise`) + add presigned `logistics_documents` to the aggregate (reuse `_presign`).
- [ ] **Step 4: Run to verify pass**, then the full logistics suite.
- [ ] **Step 5: Commit** — `feat(logistics): Fișa Documente upload/delete routes (Spaces, orphan-safe) + aggregate`.

---

### Task 8: Documente Fișa section (frontend)

**Files:**
- Modify: `jarvis/frontend/src/pages/Logistics/VehicleDetail.tsx`, `jarvis/frontend/src/api/logistics.ts`
- Test: `jarvis/frontend/src/pages/Logistics/VehicleDetail.test.tsx`

**Interfaces:**
- Consumes: `logisticsApi.uploadDocument(vehicleId, FormData)`, `deleteDocument(docId)`; `VehicleDetail` type gains `logistics_documents: FisaDocument[]`.

- [ ] **Step 1: Write failing vitest**: the Documente tab shows two sections — *Documente logistică* (`logistics_documents`, links + delete when `can_write`) and *Documente CarPark* (read-only). The "Încarcă document" affordance shows only when `can_write`.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** the upload form (file + type + title → FormData multipart) + two sections; invalidate the vehicle query on upload/delete.
- [ ] **Step 4: Run vitest** `src/pages/Logistics/` + `npm run build`.
- [ ] **Step 5: Commit** — `feat(logistics): Fișa Documente section (upload + logistics-own + CarPark)`.
