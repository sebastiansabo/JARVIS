# Editable Fișa sections — Îngrijire / Costuri / Documente (JARVIS Parc)

**Date:** 2026-12-03
**Module:** `jarvis/logistics/` (JARVIS Parc) — extends the Fișa mașinii
**Status:** Design — awaiting approval

## Intent & why

The Fișa mașinii (`/app/service/parc/:id`) shows **Îngrijire / Costuri / Documente**
read-only today (Costuri/Documente reused read-only from CarPark by VIN; Îngrijire
lists existing care tasks). The user needs to **add on the car directly**: record
or schedule an îngrijire task + measured result, add a cost, and upload a
document — saved in the **logistics module's own tables**, shown alongside the
read-only CarPark data. This reverses the Fișa design's earlier "no cost/document
entry" non-goal, by decision.

User's words: "the îngrijire, costuri, documente must be also uploaded on [the] car."

This is **Phase 1** of a broader car-profile effort. Later phases (agreed, not in
this doc): document-expiry dates + a register "next task / expiră" indicator;
damages + pictures as **logistics-own uploads**.

## Goals

- **Îngrijire** tab → "Adaugă îngrijire", two modes:
  - *Efectuat acum* — a completed care action: creates an `Îngrijire` task with
    `status='Finalizat'` + `measured_result` `{value, unit}` (12V reading / SoC %).
    Does NOT leave an open Kanban card.
  - *Programează* — a future care to-do: creates an `Îngrijire` task with
    `status='De făcut'` + a `due_at` (this also feeds the later "next planned
    task" view). Measured result optional/empty until done.
  - The tab lists the car's îngrijire tasks (today's behavior) incl. the new ones.
- **Costuri** tab → "Adaugă cost": create a **logistics-own** cost (`cost_type`,
  `amount`, `currency`, `description`, `incurred_on`). Two sections: *Costuri
  logistică* (editable, deletable) and *Costuri CarPark* (read-only, as today).
- **Documente** tab → "Încarcă document": upload a file to **Spaces** + a
  logistics-own document row (`document_type`, `title`, file). Two sections:
  *Documente logistică* (deletable, presigned links) and *Documente CarPark*
  (read-only).

## Write scope (resolved from builder-check)

Writes stay **strictly own-company**, matching the module's existing write
convention: `create_task_route` / `move_task_route` 403 unless
`vehicle.company_id == current_user.company_id` — the cross-company tenant
switcher is **read-only**. Consequences, applied consistently to all three:
- On a car the caller can *view* but not *act on* (another company's car via the
  tenant switcher / actable set), the add/upload affordances are **hidden** and
  the sections are view-only.
- The detail payload gains a **`can_write`** boolean (`vehicle.company_id ==
  current_user.company_id`) so the frontend knows whether to show the affordances.
- Every write re-checks own-company server-side (not `_can_read_company`, which is
  the wider read scope) and stamps `company_id = current_user.company_id`.

## Non-goals

- **No writing to CarPark.** Costs/documents go to new `logistics_*` tables; the
  CarPark sections stay read-only display (matched by VIN).
- No editing CarPark cost/document data from the Fișa.
- No OCR / invoice→cost transfer on logistics documents.
- No edit-in-place of a logistics cost/document this phase — **add + delete only**.
- Document-expiry dates, register "next task" column, damages/pictures — **later
  phases**, not here.

## Anti-goals (failure even if it "works")

- A cross-tenant write — adding to a car the caller may not act on. Every write
  re-checks own-company → 403.
- An **orphaned Spaces object** — file uploads but the DB insert fails. Upload →
  insert in one flow; on insert failure, best-effort `spaces_service.delete` the
  uploaded key.
- A recorded îngrijire measurement polluting the Kanban board as a phantom open
  card (→ *Efectuat acum* writes `Finalizat`, not `De făcut`).
- A CarPark/Spaces read error breaking the **editable** sections (logistics-own
  lists are independent of the CarPark read, which keeps its graceful-degrade).

## Constraints

- New tables in `jarvis/migrations/domains/schema_logistics.py` (init-on-import,
  idempotent `CREATE TABLE IF NOT EXISTS`; `create_schema_logistics` is already
  wired into `init_schema.py`), FK `vehicle_id → logistics_vehicles(id) ON DELETE
  CASCADE`, indexed on `vehicle_id`. Rows carry their own `company_id`.
- Spaces via `core.services.spaces_service` (`upload` / `delete` / presign). When
  Spaces is not enabled, fall back to link-mode (JSON `file_url`) and 400 on a
  file part, mirroring CarPark's Drive-disabled behavior. Presign logistics doc
  `file_url` the same way the Fișa presigns CarPark docs (`_presign`).
- **`create_task_route` currently DROPS `measured_result`, `status`, and `due_at`**
  (not in its request→payload dict, though `TaskRepository.TASK_FIELDS` whitelists
  them) — the route must be extended to forward them for the îngrijire-add path.
- Amounts/dates are `dict_from_row` types (float / ISO string) — no `Decimal`/`date`
  assumptions ([[reference_jarvis_base_repository_dict_from_row_types]]).
- `venv/bin/python -m pytest`; sentinel companies 990002/990003; the location
  cleanup caveat (logistics_locations.code is globally unique) does not apply here.

## The how (decided)

**Schema** (`schema_logistics.py`):
- `logistics_vehicle_costs(id, vehicle_id FK CASCADE, company_id, cost_type,
  description, amount NUMERIC(12,2), currency VARCHAR(3) DEFAULT 'RON',
  incurred_on DATE, created_by, created_at)`.
- `logistics_vehicle_documents(id, vehicle_id FK CASCADE, company_id,
  document_type, title, file_url TEXT, mime_type, file_size, uploaded_by,
  created_at)`.

**Repositories:** `LogisticsCostRepository` (`list_by_vehicle`, `create`,
`get_by_id`, `delete`), `LogisticsDocumentRepository` (same shape).

**Routes** (on `logistics_bp`, `@login_required @logistics_required`, own-company
guarded, `company_id` stamped from the caller):
- `POST /api/logistics/vehicles/<id>/costs` `{cost_type, amount, currency?,
  description?, incurred_on?}` → create; `DELETE /api/logistics/costs/<cost_id>`.
- `POST /api/logistics/vehicles/<id>/documents` — multipart (`file` part) → Spaces
  upload, or link mode (`file_url`) — + row; `DELETE /api/logistics/documents/<id>`.
- Îngrijire reuses `POST /api/logistics/tasks` with `{vehicle_id, action,
  type:'Îngrijire', status?, due_at?, measured_result?}` **after** the route is
  extended to forward `status`/`due_at`/`measured_result`.

**Aggregate:** `build_vehicle_detail` gains `logistics_costs` and
`logistics_documents` (presigned) keys + the top-level `can_write` flag, alongside
the existing read-only `carpark.{costs,documents}`.

**Frontend:** each tab gets an add/upload affordance (shown only when `can_write`)
+ two labelled sections (logistics-own editable vs CarPark read-only).
`api/logistics.ts`: `addCost`, `deleteCost`, `uploadDocument`, `deleteDocument`;
reuse/extend `createTask` for îngrijire (log-now vs schedule).

## What's left to the builder

- `cost_type` set (reuse CarPark `VALID_COST_TYPES` or a logistics list — e.g.
  transport, RAR, înmatriculare, cosmetică) and `document_type` set.
- Spaces key convention (e.g. `logistics/vehicles/<id>/<uuid>-<filename>`).
- Delete auth: own-company (same guard); hard delete (rows are not financial-
  ledger records — add/delete only this phase).
- File constraints (max size, allowed mime types) — mirror CarPark's.

## Order of work (phases within this doc)

1. **Îngrijire** — extend `create_task_route` (status/due_at/measured_result) +
   Fișa add dialog (log-now / schedule). Smallest; reuses the task model.
2. **Costuri** — `logistics_vehicle_costs` table + repo + routes + aggregate +
   Fișa section.
3. **Documente** — `logistics_vehicle_documents` table + repo + Spaces upload
   routes + aggregate + Fișa section.
