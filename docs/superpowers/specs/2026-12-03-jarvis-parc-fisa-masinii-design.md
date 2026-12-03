# Fișa mașinii — vehicle detail page for JARVIS Parc (logistics)

**Date:** 2026-12-03
**Module:** `jarvis/logistics/` (JARVIS Parc)
**Status:** Design — awaiting approval

## Intent & why

The Parc workspace (register / Kanban / Azi / Calendar) lets an operator *find*
a car, but clicking a Parc row lands on a "în curând" placeholder
(`VehicleDetail.tsx`). Operators need a single **dossier per car**: where it is,
its full history, open tasks, checklist progress, îngrijire (care) measurements,
plus its **costs and documents** (reused read-only from CarPark by VIN). This
completes the module's core navigation promised in design spec §4.1 ("Row click
→ Fișa mașinii: timeline/history, tasks, checklist, costs/care, documents").

The user flagged it directly: "Fișa mașinii nu este terminată."

## Goals

- Row-click in Parc → full Fișa at `/app/service/parc/:id`, replacing the
  placeholder. Back preserves the Parc filters/sort/tab (already works via the
  querystring + browser history).
- **Identitate** header: model, plate, VIN, order_ref, destinație, etapa_parc,
  predare, location/bay, ETA/sosit.
- **Istoric** (timeline): `logistics_vehicle_history` newest-first. **Builder
  note (settled):** the table stores 7 technical `event_type` values
  (`created`, `eta_updated`, `eta_no_open_task`, `intake_backfill`,
  `task_moved`, `reception_confirmed`, `care_measured`) with `old_value` /
  `new_value` JSONB diffs and a raw `actor` string — NOT the narrative lines in
  the mock. Phase A ships a Romanian `event_type → label` map + light
  old/new-diff formatting + actor display (resolve `actor` to a person name
  where it's a user id; pass through `intake:jarvis-alpha`-style actors as-is).
  It does NOT add new event types or richer history writes — that stays out of
  scope. The mock lines are illustrative of the rendered result, not literal
  events.
- **Task-uri**: this vehicle's `logistics_tasks` (Recepție, Îngrijire, Blocat…)
  with status / assignee / termen / measured results.
- **Checklist**: the destination's checklist template
  (`logistics_checklists` by `destinatie`). **Builder note:** the template is
  UNIQUE on `(company_id, destinatie)` — one shared template per destination,
  so its `items[].done` flags are template-level, NOT this car's progress; they
  must render as a reference list, never wired through as per-vehicle
  completion (see non-goals).
- **Îngrijire**: care tasks for this vehicle (`type = 'Îngrijire'`) with their
  generic `measured_result` JSONB (`{value, unit}` — e.g. a 12V reading or
  SoC%). **Builder note (settled):** nothing currently auto-generates Îngrijire
  tasks (care programs in `logistics_care_programs` are Setări *definitions*
  only), so for most cars this section is empty today. Phase A shows the care
  tasks that exist and an empty state otherwise — consistent with the
  VIN-neconfirmat philosophy. Auto-spawning care tasks from care programs is a
  separate future phase (non-goal).
- **Costuri**: read-only, pulled from **CarPark** cost lines for the car whose
  VIN matches (`carpark_vehicle_cost_lines` / `carpark_vehicle_costs`).
- **Documente**: read-only, pulled from **CarPark**
  (`carpark_vehicle_documents`) for the matching VIN, with presigned Spaces
  links to view/download.
- Tenant-safe on the **logistics** vehicle: the detail endpoint is scoped
  exactly like the Parc register (own company, or actable set, Admin = any).
  Opening a Parc car you may not see returns 403 — no new IDOR surface on
  logistics data.
- **CarPark Costuri/Documente are matched by VIN across ALL companies**
  (owner-approved, see Approaches). Once a user is allowed to open the Parc car,
  they see that car's full CarPark cost/document history regardless of which
  group entity owns the CarPark record — the group treats the car as one asset.
  This is deliberate, not an oversight.

## Non-goals

- **No cost/document entry in logistics.** Costs/documents are reused from
  CarPark **read-only**; creating/editing them stays in CarPark.
- **No new `logistics_cost*` / `logistics_document*` tables.** (Decision below.)
- Not editing vehicle identity from the Fișa — identity is owned by the
  intake/Recepție flow.
- No checklist *completion* tracking beyond what already exists (see "left to
  builder"): the checklist section shows the destination template; per-item
  done-state is only shown if it is already derivable (confirmed_fields /
  tasks), otherwise the items render as a reference list this phase.

## Anti-goals (failure even if it "works")

- Leaking another tenant's car through the detail endpoint (IDOR). The endpoint
  must fail closed on company scope exactly like `_acting_company_id()`.
- Showing the **wrong** car's costs/documents via a loose VIN match. Match must
  be exact on a non-empty VIN (cross-company is fine per the sub-decision; a
  *fuzzy/partial* VIN match is not). A null/blank VIN (before Recepție) shows an
  empty "VIN neconfirmat" state — never a fuzzy or partial match.
- A CarPark read error (car not in CarPark, Spaces unreachable) breaking the
  whole Fișa. Costuri/Documente degrade to an empty/error state inside their
  own section; the core sections still render.

## Constraints

- **Independent module:** logistics reads *across* to CarPark are acceptable;
  cross-module **writes** are not. Costs/documents here are reads only.
- **VIN nullable until Recepție** → Costuri/Documente are empty until the VIN is
  confirmed. This is expected, not an error.
- `BaseRepository` `query_*` returns ISO-string dates + float amounts
  (`dict_from_row`), not `date`/`Decimal` — serialize accordingly
  (see [[reference_jarvis_base_repository_dict_from_row_types]]).
- Tests run via **`venv/bin/python -m pytest`** (bare python3 → circular
  import; see [[reference_jarvis_test_venv_python]]). Real-DB tests gate on the
  logistics conftest probe (`DATABASE_URL=postgresql://localhost/defaultdb`).
- Tenant scope resolved server-side via `get_actable_company_ids`
  (`core.organization.manager_utils`), reusing the pattern established by the
  "Toate Companiile" selector ([[project_jarvis_parc_logistics_module]]).
- Spaces access via `core.services.spaces_service` (presign for document links).

## Approaches considered

### Costs & documents source (the decision that sizes the work)
- **A — New independent `logistics_*` cost/document tables** (mirror CarPark
  schema + Spaces upload). *Rejected:* duplicates data the same physical car
  already has in CarPark; requires entry UI + file-upload handling; most work.
- **B — Reuse CarPark by VIN, read-only (CHOSEN).** Fișa matches
  `logistics_vehicles.vin → carpark_vehicles (get_by_vin)` and reads that
  vehicle's cost lines + documents. No new tables, shows the real data,
  coupling is read-only and acceptable. Cost: a VIN match is required (empty
  until Recepție) and cars absent from CarPark show an empty state.
- **C — Both (own tables + display CarPark).** *Rejected for now:* most work,
  premature; B can be extended to C later if logistics-only costs are needed.

**Chosen: B.** User picked "Refolosim datele CarPark (după VIN)."

**Sub-decision — VIN match scope:** match purely by VIN, **any company**
(owner-approved: "După VIN, orice companie"). The CarPark `get_by_vin` is not
company-filtered and stays that way here — the group treats the car as one
asset across entities, so the Fișa shows the car's full CarPark cost/document
history wherever the CarPark record lives. The logistics vehicle itself is
still fully tenant-gated, so this only ever applies to a car the viewer is
already permitted to open. *Rejected alternatives:* same-company-only
(fail-closed) — would hide costs for a car whose CarPark record is under a
different group entity, which is common with the holding-co split; actable-set
only — unnecessary given the owner wants the full picture.

### Page structure
Tabbed detail under an identity header card, mirroring existing JARVIS detail
layouts. Tabs: **Istoric · Task-uri · Checklist · Îngrijire · Costuri ·
Documente**. Identity header always visible; "← Înapoi la Parc" button.
*Alternative (single long scroll)* rejected: tabs match the rest of the app and
keep the greenfield CarPark reads (Costuri/Documente) lazy/contained.

```
← Înapoi la Parc
┌───────────────────────────────────────────────────────────┐
│ Audi A4 · B-123-ABC            [Expunere] [Pregătit] [AAP]  │
│ VIN WAUZ…456 · AW-1203 · Calea Turzii / A-02 · sosit 28 nov │
└───────────────────────────────────────────────────────────┘
[ Istoric ][ Task-uri ][ Checklist ][ Îngrijire ][ Costuri ][ Documente ]
  09:00  Recepție confirmată · bay A-02 · Ion P.
  28 nov Transport finalizat → În stoc
  …
```

## The how (decided)

**Backend** — one company-scoped aggregate endpoint:
`GET /api/logistics/vehicles/<int:id>` →
```
{ vehicle:{…identity, location_name, position_code},
  history:[…], tasks:[…], checklist:{destinatie, items:[…]},
  care:[…tasks type Îngrijire…],
  carpark:{ matched:bool, vin:str|null,
            costs:[…] , documents:[…presigned url…] } }
```
- Scope guard identical to `_acting_company_id()`: the vehicle's `company_id`
  must be in the caller's actable set (Admin = any), else **403**; unknown id →
  **404**.
- Costuri/Documente: if `vehicle.vin` is non-empty, `get_by_vin(vin)` on the
  CarPark vehicle repo; then that vehicle's cost lines + documents. Wrapped so a
  CarPark/Spaces failure yields `{matched:false}` or an empty section, never a
  500 for the whole Fișa.
- Reuses existing repos: `logistics` vehicle/history/task/checklist repos +
  CarPark `vehicle_repository.get_by_vin`, `cost_line_repository`, the CarPark
  document repository, and `spaces_service` for presigning.

**Frontend** — replace `pages/Logistics/VehicleDetail.tsx` placeholder with the
real tabbed page; add the `getVehicleDetail(id)` call in `api/logistics.ts`;
TanStack Query; company scope from `logisticsStore`; tabs + section components
mirroring existing detail pages. Keep the existing back-to-Parc behavior.

**Tests** (venv pytest + vitest):
- Tenant isolation: a non-admin cannot open another company's car (403).
- 404 on unknown id.
- VIN null → `carpark.matched=false`, Costuri/Documente empty state.
- VIN match → CarPark costs + documents returned (documents carry presigned
  URLs); CarPark read error degrades gracefully, core sections still present.
- Each section renders; back preserves Parc state.

## What's left to the builder

- Exact endpoint shape: one aggregate (recommended, mirrors dashboard/calendar)
  vs. sub-resources per tab (lazy-load). Builder's call; aggregate is the
  default.
- Checklist completion state: template-only this phase, unless a per-item
  done-state is already derivable from `confirmed_fields`/tasks without new
  schema — then show it.
- Whether document presigned URLs are generated per-request server-side (default
  yes) and their TTL.
- Precise tab order and which CarPark cost/document repo methods to call
  (verify method names at implementation time).
- Serialization of float amounts / ISO dates from `dict_from_row` at the route
  boundary.

## Order of work

1. **Fișa mașinii** (this doc) — Phase A core sections first (Identitate /
   Istoric / Task-uri / Checklist / Îngrijire), then the CarPark-by-VIN Costuri
   + Documente sections, all behind the one endpoint.
2. **Calendar** (separate, next) — mirror the Foi de Parcurs / Hub
   `Zi/Săptămână/Lună` time-grid calendar; decide whether to add an `An` view.
