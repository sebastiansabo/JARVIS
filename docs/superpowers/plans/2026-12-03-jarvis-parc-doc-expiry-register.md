# Fișa phase 2 — doc expiry + register next-task/expiry + daily alert — Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use `- [ ]`.

**Goal:** Add an expiry date to logistics documents (surfaced on the Fișă + a daily email alert), and add "Următorul task" + a document-expiry badge to the Parc register.

**Spec:** `docs/superpowers/specs/2026-12-03-jarvis-parc-doc-expiry-register-design.md`

## Global Constraints

- Tests via `DATABASE_URL=postgresql://localhost/defaultdb ../venv/bin/python -m pytest` + `npx vitest run`; `npm run build` clean.
- Register subqueries correlate to `v.id` (already company-scoped by `company_scope_clause`) — no new scoping needed, but don't add an un-correlated query.
- `expires_on`/`due_at` are ISO strings from `dict_from_row`; compare dates in SQL (`CURRENT_DATE`), not lexically in Python beyond YYYY-MM-DD.
- Scheduler job: gate on the existing `_scheduler_enabled()`/lock; `misfire_grace_time`, `coalesce`; never raise into the scheduler (mail failure is logged).
- Warn window `_EXPIRY_WARN_DAYS = 30`. A document with no `expires_on` never badges/alerts.

## Review Focus

- **No-expiry document** → `doc_alert = 'none'`, never in the alert digest. *(Tasks 2, 3)*
- **Register subquery tenant-safety** → `next_task`/`doc_alert` read only this car's (v.id) tasks/docs; a cross-tenant row never leaks. *(Task 2)*
- **Expired vs expiring boundary** → `expires_on < today` → expired; `today ≤ expires_on ≤ today+30` → expiring; `> today+30` → none. *(Tasks 2, 3)*
- **Alert never crashes the scheduler** → a `send_email` failure is caught/logged; the job returns. *(Task 3)*
- **Own-company** on setting `expires_on` (upload route already guards). *(Task 1)*

---

### Task 1: `expires_on` on logistics documents

**Files:** Modify `migrations/domains/schema_logistics.py`, `logistics/repositories/document_repository.py`, `logistics/routes/documents.py`; Test `tests/logistics/test_vehicle_documents.py`.

- [ ] Write failing test: upload (link mode) with `expires_on:'2027-01-15'` → persisted; aggregate `logistics_documents[0].expires_on == '2027-01-15'`.
- [ ] Run → fail. Implement: `ALTER TABLE logistics_vehicle_documents ADD COLUMN IF NOT EXISTS expires_on DATE`; `DOCUMENT_FIELDS += 'expires_on'`; upload route reads `expires_on` (link + multipart) into the create payload.
- [ ] Run → pass. Commit `feat(logistics): expires_on on logistics documents`.

### Task 2: register next-task + doc-status

**Files:** Modify `logistics/repositories/vehicle_repository.py` (list_vehicles SELECT); Test `tests/logistics/test_tenant_scope.py` or a new `test_register_columns.py`.

- [ ] Write failing test (real DB): a vehicle with a future non-finalized task → `next_task` is `{action, due_at}`; with a doc `expires_on < today` → `doc_alert == 'expired'`; with one `today+10` → `'expiring'`; with none → `'none'`; `next_task` null when no planned task.
- [ ] Run → fail. Implement the two correlated subqueries in the SELECT:
      `next_task` = `(SELECT json_build_object('action',t.action,'due_at',t.due_at) FROM logistics_tasks t WHERE t.vehicle_id=v.id AND t.status<>'Finalizat' AND t.due_at IS NOT NULL ORDER BY t.due_at ASC LIMIT 1)`;
      `doc_alert` = `(SELECT CASE WHEN bool_or(d.expires_on < CURRENT_DATE) THEN 'expired' WHEN bool_or(d.expires_on <= CURRENT_DATE + ${_EXPIRY_WARN_DAYS}) THEN 'expiring' ELSE 'none' END FROM logistics_vehicle_documents d WHERE d.vehicle_id=v.id AND d.expires_on IS NOT NULL)` (returns 'none' over zero rows).
- [ ] Run → pass + full logistics suite. Commit `feat(logistics): register next_task + doc_alert columns`.

### Task 3: daily expiry email alert

**Files:** Create `logistics/services/expiry_alerts.py` (pure query+format), `tasks/logistics_alerts.py` (job); Modify `tasks/cleanup.py` (register cron); Test `tests/logistics/test_expiry_alerts.py`.

- [ ] Write failing test (real DB): seed docs (expired, expiring≤30, far-future, no-expiry) under a sentinel company; `find_expiring_documents()` returns only the expired + expiring ones, grouped by company; `build_alert_html(groups)` includes their titles/dates; far-future + no-expiry excluded.
- [ ] Run → fail. Implement `find_expiring_documents(warn_days=30) -> {company_id: [docs]}` (SQL `expires_on < CURRENT_DATE OR expires_on <= CURRENT_DATE + warn_days`) + `build_alert_html`. `tasks/logistics_alerts.py::send_expiry_alerts()` → for each company, `send_email(...)` (best-effort try/except, logged). Register in `start_scheduler` as `scheduler.add_job(send_expiry_alerts, 'cron', hour=8, id='logistics_doc_expiry', replace_existing=True, misfire_grace_time=300, coalesce=True)`.
- [ ] Run → pass. Commit `feat(logistics): daily document-expiry email alert (scheduler)`.

### Task 4: Fișă Documente expiry badge + date field

**Files:** Modify `frontend/src/api/logistics.ts` (LogisticsDocument += expires_on), `frontend/src/pages/Logistics/VehicleDetail.tsx`; Test `VehicleDetail.test.tsx`.

- [ ] Write failing vitest: a document with `expires_on` in the past renders an **expirat** badge; the upload dialog has an "Expiră la" date input.
- [ ] Run → fail. Implement: add `expires_on` to the type + a `docExpiryStatus(expires_on)` helper (none/expiring/expired) + badge; add the date field to the upload FormData.
- [ ] Run vitest + build. Commit `feat(logistics): Fișă document expiry badge + date`.

### Task 5: register "Următorul task" + doc-expiry columns

**Files:** Modify `frontend/src/api/logistics.ts` (ParcVehicleRow += next_task, doc_alert), `frontend/src/pages/Logistics/Parc.helpers.ts` (+ formatting), `frontend/src/pages/Logistics/Parc.tsx`; Test `Parc.helpers.test.ts`.

- [ ] Write failing vitest (helpers): `nextTaskLabel({action,due_at})` → `"<action> · <date>"`, null → `'—'`; `docAlertBadge('expired')` → label/variant, `'none'` → null.
- [ ] Run → fail. Implement the helpers + wire two columns into the Parc register table.
- [ ] Run vitest + build. Commit `feat(logistics): Parc register next-task + doc-expiry columns`.
