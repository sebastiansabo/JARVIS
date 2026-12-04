# JARVIS Parc — Flux 01: Mașină nouă / Client direct — Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use `- [ ]`.
> Save this file as `docs/superpowers/plans/2026-12-04-jarvis-parc-flux-01-masina-noua-client-direct.md`.
> Scope: the whole plan, in `sebastiansabo/JARVIS` only. The jarvis-alpha side is implemented separately (by another agent) against `docs/integrations/jarvis-alpha-parc-contract.md`; this plan builds and tests every endpoint that contract names. Do not touch the jarvis-alpha repo.
> The decisions in section 3 are settled. Execute task by task, in order, one commit per task.

**Repos:** `sebastiansabo/JARVIS` (Parc: UI at `/app/service/parc` → `jarvis/frontend/src/pages/Logistics/`, backend `jarvis/logistics/`) and `sebastiansabo/jarvis-alpha` (the Dispo table). This plan extends the existing Parc code: reception dialog, Kanban, VIN-linked damage records, tenant checks. It replaces none of it.

**Goal:** Make the existing Parc module run the full "new car for a direct client" flow: reception from the Curtici trailer with VIN/CMR and damage handling, then delivery preparation gated by blockers, ending in `Pregătit de predare` only when every check is closed.

**Source of truth:** `JARVIS_Parc_Flux_01_Masina_Noua_Client_Direct-2.pdf` (3 pages, page 3 = "Decizii confirmate pentru JARVIS") plus the owner's answers of 2026-12-04. Section 1 restates the rules so this file is self-contained.

**Out of scope:** second-hand and stock-car flows (Flux 02/03), the handover itself (`Predat`), claim handling inside the importer, any change to `jarvis/carpark/` tables.

---

## 1. Confirmed business rules

| # | Rule | Owner |
|---|---|---|
| R1 | At arrival Logistics identifies each car on the trailer by VIN and CMR and looks it up in the Dispo "Tranzit" list. | Logistică |
| R2 | A car physically on the trailer is always received, even without a sure match. If the VIN is not in "Tranzit", the full Curtici stock is checked; the reception is kept on VIN + CMR until Dispo clarifies the position. | Logistică checks on the spot, Dispo follows up |
| R3 | An expected car that did not arrive stays open ("Recepție deschisă"). Dispo follows up with Curtici or the transporter and gives Logistics the new ETA. | Dispo |
| R4 | On unload Logistics runs the reception inspection checklist for every VIN. | Logistică |
| R5 | Damage is written on the CMR before signing, with overview and detail photos. Signed CMR and photos are attached to the reception. | Logistică |
| R6 | After inspection and CMR attachment Logistics confirms delivery to dealer. JARVIS updates the Dispo position matched by VIN to "Delivered to dealer". A damaged car is still confirmed as received ("daună CMR"). | Logistică → Dispo |
| R7 | When a CMR damage is recorded, JARVIS notifies the sales person for that VIN, who can talk to the client and postpone. | JARVIS → Vânzări |
| R8 | Logistics sends the importer the VIN, signed CMR and photos, and tracks the answer. The importer (usually Porsche România) handles the claim against the transporter. | Logistică (internal), importer (external) |
| R9 | Service repairs, verifies and closes the repair per VIN. Until it is closed, `Pregătit de predare` and handover are blocked. Sales may record a provisional delivery request meanwhile. | Service |
| R10 | Without damage the car stays in the dealer yard until Sales requests delivery. | — |
| R11 | Sales requests delivery preparation 2 days before the date agreed with the client. Dispo and Logistics are notified. A shorter notice is allowed and only raises a warning. | Vânzări |
| R12 | Dispo sets the warranty start date. That date determines the number plate date. Logistics prepares the plates for the same date. Issuing plates requires both the client's fiscal certificate and insurance, sent by Sales to Dispo and Logistics. | Dispo, Logistică, Vânzări |
| R13 | Service runs the technical delivery check. On failure Service states the problem and ETA, fixes and re-verifies. The car must pass before cosmetics and handover. | Service |
| R14 | After the technical check, Logistics runs cosmetics: wash, clean, polish. | Logistică |
| R15 | Sales sends the ordered accessories list to Dispo, Logistics and Service. Logistics physically checks them in the car. A missing one is marked "Accesoriu nepregătit" and the sales person is told, with ETA if known. | Vânzări, Logistică |
| R16 | On any open blocker the sales person contacts the client and either keeps the date or agrees a new one, records it and notifies Dispo and Logistics. **Changing the date never clears a blocker.** | Vânzări |
| R17 | Ready gate: Logistics can mark `Pregătit de predare` and move the car to the showroom delivery area only when all four hold: Service signed off, cosmetics complete, plates ready with the warranty date aligned, every ordered accessory present. No open repair. | Logistică |

New status names in the UI ("Recepție deschisă", "Numere blocate", "Accesoriu nepregătit", "Livrare blocată: reparație deschisă") are interface proposals. The rules above decide when handover may happen.

---

## 2. What already exists in Parc (verified in the repo on 2026-12-04)

| Need | Existing piece | Gap |
|---|---|---|
| "Tranzit" list | `logistics_vehicles` rows with `etapa_parc = 'În tranzit'`, created by the jarvis-alpha feed (`services/rules.py: handle_transport_in_derulare`) | No VIN lookup endpoint for the yard; no handling of a VIN that is not in the list |
| Reception | `services/moves.py`: Recepție → Finalizat gate requires `vin, location_id, position_id, keys, condition`, flips `etapa_parc` to `În pregătire`, atomic, with history | No inspection checklist state, no CMR requirement, no damage branch, nothing sent back to Dispo |
| Missing car follow-up | → `Blocat` gate already requires a responsible person and a next action | Not wired to "missing at unload"; no Dispo notification |
| Damage | `logistics_vehicle_damages` (zone, description, severity, one photo), `logistics_vehicle_photos`, `logistics_vehicle_documents` | No CMR flag, no repair lifecycle, no claim tracking, one photo per damage |
| Handover readiness | `logistics_vehicles.predare` enum: `În așteptare`, `Pregătit de predare`, `Blocat`, `Predat` | No service writes it; nothing enforces a gate |
| Work items | `logistics_tasks` with types `Recepție, Îngrijire, Programare, Documente, Predare`, Kanban board, history on every move | No notion of flow steps or dependencies between tasks |
| Checklists | `logistics_checklists`: one template per `destinatie` | Template only, no per-vehicle completion |
| Notifications | `core.notifications.notify.notify_user / notify_users` | Not used by logistics for these events |
| Dispo table | Lives in **jarvis-alpha** (`components/disponent-optimised/`, `lib/disponent-optimised/`). Status options include `În tranzit către dealer`, `Intrare Curtici`, `În stoc`, `Livrat dealer`, `Livrat client`. Columns include VIN, `Consilier de vânzări`, `Destinație client` (Intern/Extern), `Tip stoc` (Comandă, Stoc AW, Test drive, Custodie), `Livrare dealer`, `Livrare client` | jarvis-alpha has **no** call to Parc yet. The Parc intake endpoint exists but nothing feeds it from the Dispo table. jarvis-alpha calls JARVIS, never the reverse (as its CarPark sync does today); its side is built separately against the contract file |
| UI | `pages/Logistics/`: Parc register, Kanban, Azi, Calendar, `VehicleDetail` tabs (Sinteză, Pregătire, Îngrijire, Poze & Daune, Istoric), `ConfirmReceptionDialog` | No delivery tab, no blocker display |

Mapping of the flow's terms to real data: "Tranzit" list = Dispo rows with status `În tranzit către dealer`; full Curtici stock = rows with status `Intrare Curtici`; "Delivered to dealer" = status `Livrat dealer` plus the `Livrare dealer` date; sales person = `Consilier de vânzări`; entry into the flow = whichever Dispo status is selected as trigger in Setări (D1).

Design consequence: all traffic between the two apps is initiated by jarvis-alpha, as it is today for CarPark. Reuse the task board as the execution surface and the `predare` column as the readiness axis. Add facts (delivery request, accessories, repair state), and compute readiness from facts in one service. Do not add a parallel workflow engine.

---

## 3. Decisions (settled by the owner on 2026-12-04)

| # | Decision | Consequence in this plan |
|---|---|---|
| D1 | The Dispo status that makes a car enter the flow is **a setting**, not code. Parc receives the list of Dispo statuses from jarvis-alpha and Setări lets an admin choose which status triggers entry. | Task 5c: status catalog endpoint, status-role settings (`intrare_flux`, `stoc_curtici`, `livrat_dealer`), and a generic `Status Dispo` intake rule that resolves the role from the settings. No Dispo status string is hardcoded in Parc. |
| D2, D3 | The Dispo table lives in jarvis-alpha. | jarvis-alpha initiates all traffic (built separately from the contract file); Parc mirrors Curtici rows for the VIN lookup and exposes outbound events. |
| D4 | The two-day notice is a **warning only**, never a rejection. | Task 7. Counted in calendar days. |
| D5 | `Consilier de vânzări` is already mapped to a JARVIS user inside jarvis-alpha. | The feed sends `sales_user_id` and the advisor name; Parc does no name matching. A row without a mapped user falls back to the Dispo group for notifications. |
| D6 | "Dispo" is a group of users. | JARVIS has roles but no user-group table, so Task 1 adds `logistics_group_members` and Setări → Utilizatori gets a group editor. The same groups (`Dispo`, `Logistică`, `Vânzări`, `Service`) drive notifications and who may close which step. |
| D7 | Sales access to Parc is gated. | A separate permission, off by default, opens only the delivery surface (request, date change, accessories list, documents). It does not grant `can_access_logistics`. |

---

## 4. Where the flows split

All cars share one trunk: feed entry, arrival, VIN and CMR check, inspection, damage handling, `Livrat dealer` (Phase A). The split happens at one point only: **when the reception is confirmed**, by the car's destination. Before that point nothing differs; after it each destination has its own steps, checklist and ready rules.

| Destination (business) | Parc `destinatie` today | Dispo data that identifies it | Status in this plan |
|---|---|---|---|
| New car for a direct client | `Intern` | `Tip stoc = Comandă`, `Destinație client = Intern` | **Flux 01, fully specified here** |
| Car for export | `Export` | `Destinație client = Extern` | Branch reserved, steps not yet defined by the owner |
| Car delivered in another city | none | not identified yet | Not a separate branch by default: Flux 01 plus a transport leg and a delivery location on the delivery request. Owner to confirm. |
| Car for the showroom | `Expunere` | `Tip stoc = Stoc AW` | Branch reserved, steps not yet defined |
| Car stocked in the backyard | none (`etapa_parc = 'În stoc'`) | `Tip stoc = Stoc AW` | Branch reserved; needs a `Stoc` destination value |
| Second-hand (Audi Approved :plus) | `AAP` | — | Branch reserved |

Mechanism, so Flux 01 is not hardcoded:

- One registry `logistics/flows.py`: `FLOWS[destinatie] = {steps, dependencies, blocker_kinds, needs_delivery_request}`. Flux 01 is the entry for `Intern`. Step and blocker names live in `logistics/flow_steps.py`.
- `services/delivery.py` creates tasks from the registry entry of the car's destination, never from a fixed list.
- `services/readiness.py` evaluates only the blocker kinds the car's flow declares. A destination with no registry entry reports `ready: false` with blocker `flux_nedefinit`, so an undefined flow can never reach `Pregătit de predare` by accident.
- The destination is set from the feed (`destinatie` in the payload, derived in jarvis-alpha from `Tip stoc` and `Destinație client`) and can be corrected by Logistics at reception. Changing it after tasks exist is a deliberate action with history, and re-creates the open tasks from the new flow.
- The existing per-destination checklist template (`logistics_checklists`) stays the inspection and preparation checklist source for each branch.

---

## Global Constraints

- Tests: from `jarvis/`, `DATABASE_URL=postgresql://localhost/defaultdb ../venv/bin/python -m pytest tests/logistics -q` (repo venv python, never bare `python3`), `npx vitest run`, `npm run build` clean.
- No SQL in services or routes. All DB access through `logistics/repositories/`. Schema changes only in `migrations/domains/schema_logistics.py`, idempotent (`CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`). Never drop or rename existing columns.
- Parc never writes another module's tables. CarPark stays read-only from here.
- Every write is own-company: `vehicle.company_id == current_user.company_id`, else 403. `company_id` stamped on every new row.
- Every state change writes one `logistics_vehicle_history` row. Multi-row state changes run in one `execute_many()` transaction, as `_confirm_reception` does.
- Gates raise `MoveError(code)` before any write; routes map to `400 {error: code}`.
- Enum strings are Romanian with diacritics, defined once as module constants and mirrored in `frontend/src/api/logistics.ts`.
- The feed never sets `predare`. Only an employee action does (design spec §1).
- UI stays inside the existing shadcn components and CSS variables. Target `frontend/src/`, not Jinja templates.
- Uploads go through `routes/_uploads.py` (15 MB cap, orphan cleanup, `logistics/vehicles/<id>/` keys).
- TDD per task: failing test, implement, green, full logistics suite, one commit per task.

## Review Focus

- **Readiness is computed in one place** (`services/readiness.py`) and every path that sets `Pregătit de predare` goes through it. *(Tasks 6, 9)*
- **A date change never clears or closes a blocker.** Dedicated test. *(Task 7)*
- **The two-day notice only warns.** A request inside 2 days is saved, flagged and visible to Dispo and Logistics; no code path rejects on it. *(Task 7)*
- **jarvis-alpha stays the only writer of the Dispo table.** Parc never calls jarvis-alpha; it exposes events that jarvis-alpha pulls. *(Task 5)*
- **No Dispo status string decides behaviour in code.** Entry, Curtici mirror and the return status come from settings. *(Task 5c)*
- **The contract file matches the routes.** Every example in it is replayed by a test. *(Task 5d)*
- **Open repair blocks ready and handover, but not a provisional request.** *(Tasks 4, 6, 7)*
- **Reception stays atomic** after the new checks are added; a failed CMR or checklist check writes nothing. *(Task 2)*
- **Cosmetics cannot finish before the technical check passes.** *(Task 8)*
- **Plates cannot be marked ready without both documents and a warranty date; plates date equals warranty date, not separately editable.** *(Task 8)*
- **Unmatched VIN reception later merges with the feed row instead of duplicating.** *(Task 3)*
- **Tenant guards** on every new route. *(all)*
- **No Flux 01 step list outside `logistics/flows.py`.** Task creation and readiness read the registry; a destination without an entry cannot become ready. *(Tasks 6, 7)*
- **Group and permission gates:** only `Service` closes a repair or the technical check, only `Dispo` sets the warranty date, only `Logistică` marks ready; a user with only `can_request_delivery` reaches the delivery surface and nothing else. *(Tasks 1, 4, 8, 9, 11)*

---

## Phase A — Inbound: trailer to yard

### Task 1: schema additions

**Files:** Modify `migrations/domains/schema_logistics.py`, `repositories/vehicle_repository.py` (`VEHICLE_FIELDS`), `repositories/task_repository.py` (`TASK_FIELDS`), `repositories/damage_repository.py`; Test `tests/logistics/test_schema.py`.

- [ ] Failing test: columns and tables below exist after `init_db()`, re-run is a no-op.
- [ ] `logistics_vehicles`: `sales_user_id INTEGER`, `sales_advisor_name VARCHAR(200)`, `tip_stoc VARCHAR(30)`, `client_name VARCHAR(200)`, `association_status VARCHAR(20) NOT NULL DEFAULT 'Asociat'` (`Asociat`, `În clarificare`), `received_cmr_document_id INTEGER`, `reception_checklist JSONB NOT NULL DEFAULT '[]'`.
- [ ] `logistics_tasks`: `flow_step VARCHAR(40)` (indexed), `depends_on_step VARCHAR(40)`, `eta TIMESTAMP`.
- [ ] `logistics_vehicle_damages`: `source VARCHAR(20) NOT NULL DEFAULT 'Altă daună'` (`Daună CMR`, `Altă daună`), `repair_status VARCHAR(20)` (`Deschisă`, `Închisă`), `repair_closed_by INTEGER`, `repair_closed_at TIMESTAMP`, `claim_status VARCHAR(30)` (`De trimis`, `Trimis la importator`, `Răspuns primit`, `Închis`), `claim_sent_at TIMESTAMP`, `claim_notes TEXT`.
- [ ] `logistics_vehicle_photos`: `damage_id INTEGER REFERENCES logistics_vehicle_damages(id) ON DELETE SET NULL`.
- [ ] New `logistics_group_members (id, company_id, group_name, user_id, created_at)`, unique on `(company_id, group_name, user_id)`; `group_name` in `Dispo`, `Logistică`, `Vânzări`, `Service`. Repository `group_repository.py` with `members(company_id, group)` and `is_member(user_id, group)`; `routes/users.py` gets `PUT /api/logistics/groups/<group>/members` (full logistics access required, own-company users only).
- [ ] `roles`: `ADD COLUMN IF NOT EXISTS can_request_delivery BOOLEAN DEFAULT FALSE`. No auto-sync from other flags. A decorator `delivery_surface_required` accepts `can_access_logistics` or `can_request_delivery`.
- [ ] New `logistics_dispo_statuses (id, company_id, status VARCHAR(100), position INTEGER, updated_at)`, unique on `(company_id, status)`; and `logistics_dispo_status_map (id, company_id, role VARCHAR(30), status VARCHAR(100), updated_by, updated_at)`, unique on `(company_id, role, status)`; `role` in `intrare_flux`, `stoc_curtici`, `livrat_dealer`.
- [ ] New `logistics_dispo_stock` (mirror of Dispo rows still in the Curtici stock, used only for the VIN lookup: `vin, order_ref, model, dispo_status, sales_advisor_name, company_id, updated_at`, unique on `company_id, vin`), `logistics_delivery_requests`, `logistics_delivery_accessories`, `logistics_outbound_events` (shapes in Tasks 5, 7, 8).
- [ ] Green, commit `feat(logistics): schema for Flux 01 (reception, damage lifecycle, delivery)`.

### Task 2: reception with inspection checklist, CMR and damage branch (R4, R5, R6)

**Files:** Modify `services/moves.py`, `routes/tasks.py`, `frontend/.../components/ConfirmReceptionDialog.tsx`, `api/logistics.ts`; Create `services/reception.py`; Test `tests/logistics/test_move_reception.py`, `test_reception_damage.py`, `ConfirmReceptionDialog.test.tsx`.

- [ ] Failing tests: reception without a signed CMR document → `MoveError('reception_requires_cmr')`, nothing written; `condition = 'Cu daună'` without at least one `Daună CMR` record carrying at least 2 photos → `MoveError('reception_damage_incomplete')`; incomplete inspection checklist → `MoveError('reception_checklist_incomplete')`; happy path still atomic and still writes `task_moved` + `reception_confirmed`.
- [ ] Extend `ctx['reception']` with `cmr_document_id`, `checklist` (items from the destinatie template, each ticked), `has_damage`. Keep the existing five fields and the bay tenant guard untouched.
- [ ] On success with damage: inside the same transaction set each CMR damage `repair_status = 'Deschisă'`, `claim_status = 'De trimis'`; history `reception_confirmed` carries `has_damage`.
- [ ] Dialog: checklist section, CMR upload (document type `cmr`), "Daună observată" toggle that requires damage rows with overview + detail photos before submit.
- [ ] Green, commit `feat(logistics): reception gate with inspection checklist, CMR and damage`.

### Task 3: VIN lookup and unmatched reception (R1, R2)

**Files:** Create `routes/reception.py`, register in `logistics/__init__.py`; Modify `repositories/vehicle_repository.py`, `services/rules.py`; Test `tests/logistics/test_reception_lookup.py`.

- [ ] Failing tests: `GET /api/logistics/reception/lookup?vin=` → `{match: 'tranzit', vehicle, task}` for an in-transit car, `{match: 'parc'}` for a car already received, `{match: 'curtici', dispo}` for a VIN found only in `logistics_dispo_stock` (still shown in the Curtici stock), `{match: 'none'}` otherwise; other-company VIN is never returned.
- [ ] New handler `handle_stoc_curtici` in `services/rules.py`: upserts `logistics_dispo_stock` and creates no vehicle and no task. An entry into the flow for the same VIN removes the mirror row. It is reached through the `Status Dispo` rule of Task 5c (role `stoc_curtici`), and stays registered under the literal code `Stoc Curtici` for tests and the simulator. Rule handlers also store `tip_stoc`, `sales_advisor_name`, `sales_user_id`, `client_name` from the payload, through `_apply_confirmed_guard`.
- [ ] `POST /api/logistics/reception/unmatched` `{vin, cmr_document, note}` → creates a vehicle with `order_ref = 'VIN:<vin>'`, `association_status = 'În clarificare'`, an open Recepție task, history `reception_unmatched`, and notifies the members of the `Dispo` group (D6).
- [ ] Failing test then implementation: a later `Transport in derulare` event carrying that VIN resolves the same row through `get_vehicle_by_order_ref_or_vin`, replaces the placeholder `order_ref`, sets `association_status = 'Asociat'`, creates no second vehicle and no second Recepție task. Confirmed fields stay protected by `_apply_confirmed_guard`.
- [ ] A `curtici` match is received the same way as `none`, but pre-filled from the mirror row, and the Dispo notification says the position is still shown in the Curtici stock (R2).
- [ ] Green, commit `feat(logistics): VIN lookup and unmatched reception`.

### Task 4: missing car, damage file, repair lifecycle, notifications (R3, R7, R8, R9)

**Files:** Create `services/damage_flow.py`, `services/notifications.py`; Modify `routes/damages.py`, `routes/tasks.py`, `services/moves.py`; Test `tests/logistics/test_damage_flow.py`, `test_missing_at_unload.py`.

- [ ] Missing at unload: `POST /api/logistics/tasks/<id>/missing` moves the Recepție task to `Blocat` through `move_task` with `responsible = 'Dispo'` and a next action, history `reception_missing`, notifies Dispo. Dispo's answer and new ETA update the task `due_at` through the existing ETA path.
- [ ] On CMR damage at reception: create task `flow_step = 'damage_claim'` (type `Documente`, owner Logistică, "Trimite dosarul de daună la importator") and task `flow_step = 'damage_repair'` (owner Service). Notify `sales_user_id` when set (R7); when not set, notify the Dispo group and record that no seller was linked.
- [ ] `PATCH /api/logistics/damages/<id>/claim` updates `claim_status`, `claim_sent_at`, `claim_notes`; history on each change. Claim state never affects readiness.
- [ ] `damage_repair` → `Finalizat` gate: sets `repair_status = 'Închisă'`, `repair_closed_by/at` in the same transaction; only a Service-group user may do it.
- [ ] Failing test first: with any `Daună CMR` in `repair_status = 'Deschisă'`, readiness reports blocker `reparatie` (consumed in Task 6).
- [ ] Green, commit `feat(logistics): damage claim tracking, repair lifecycle, missing-car follow-up`.

### Task 5: expose "Livrat dealer" for the Dispo table (R6)

**Files:** Create `repositories/outbound_event_repository.py`, `routes/outbound.py`; Modify `services/moves.py`; Test `tests/logistics/test_outbound_events.py`.

- [ ] `logistics_outbound_events (id, order_ref, vin, code, payload JSONB, created_at, delivered_at, company_id)`.
- [ ] Reception confirm enqueues code `Livrat dealer` (payload: vin, order_ref, arrived_at, `has_damage`, and `dispo_status` = the status configured for role `livrat_dealer`, null when none is configured) inside the reception transaction. Unmatched receptions enqueue only after association.
- [ ] `GET /api/logistics/outbound/events?company_id=&after=<id>&limit=` → `{events, has_more}` and `POST /api/logistics/outbound/events/ack {company_id, up_to_id}` → `{acked}`; `company_id` required, shared-secret auth identical to `_check_intake_auth` (fail closed). At-least-once delivery; shapes exactly as in the contract file, section 3.4 and 3.5.
- [ ] Green, commit `feat(logistics): outbound events for Dispo (Livrat dealer)`.

### Task 5c: Dispo status catalog and trigger settings (D1)

**Files:** Create `repositories/dispo_status_repository.py`, `routes/dispo_statuses.py`, `frontend/.../SetariStatusuriDispo.tsx`; Modify `services/rules.py`, `routes/intake.py`, `Setari.tsx`, `api/logistics.ts`, `SetariSincronizare.tsx`; Test `tests/logistics/test_dispo_statuses.py`, `test_intake_status_dispo.py`, `SetariStatusuriDispo.test.tsx`.

- [ ] `PUT /api/logistics/intake/statuses` (shared-secret auth, body `{company_id, statuses: [str]}`): replaces the catalog for that company, keeps order, never deletes a status that is still mapped to a role (it is kept and flagged `missing_in_dispo`). Failing tests: auth 401/503 like the events route; idempotent; cross-company isolation.
- [ ] Browser routes (`@login_required`, `logistics_required`, own company): `GET /api/logistics/dispo-statuses` → `{statuses, map, catalog_updated_at}`; `PUT /api/logistics/dispo-statuses/map` `{role, statuses: [str]}`. A status may hold one role only; history of who changed it.
- [ ] New intake code `Status Dispo`: `handle_status_dispo` reads `payload.status`, resolves its role from `logistics_dispo_status_map` and delegates: `intrare_flux` → `handle_transport_in_derulare` (ETA from `payload.eta`); `stoc_curtici` → `handle_stoc_curtici`; no role → `{"result": "ignored"}` (still logged with the raw status, so Setări → Sincronizare shows which statuses arrive unmapped). A repeat with the same role and a changed `payload.eta` behaves as `ETA actualizat`. The stale-event guard and `_apply_confirmed_guard` apply unchanged.
- [ ] Failing tests: the same event is ignored before the mapping exists and creates the vehicle + Recepție task after; changing the trigger status in settings changes which events enter, without a deploy; a car already received is never moved back to `În tranzit` by a late status event.
- [ ] `GET /api/logistics/intake/mapping` additionally returns `status_map: {intrare_flux: [...], stoc_curtici: [...], livrat_dealer: [...]}` so jarvis-alpha can push only relevant rows.
- [ ] Setări → new section "Statusuri Dispo": three pickers fed by the catalog, a note when the catalog has never been received (with a manual entry fallback), a warning for mapped statuses flagged `missing_in_dispo`. Defaults are **not** pre-selected: until an admin picks a trigger status, no car enters from `Status Dispo` events and the Sincronizare panel says so.
- [ ] Green, commit `feat(logistics): Dispo status catalog, trigger settings, Status Dispo intake rule`.

### Task 5d: write the jarvis-alpha contract into the repo

- [ ] Save the provided `jarvis-alpha-parc-contract.md` as `docs/integrations/jarvis-alpha-parc-contract.md`. After Tasks 3, 5 and 5c, correct it wherever the built endpoints differ, and add one pytest module `tests/logistics/test_alpha_contract.py` that replays every request example in the contract against the real routes.

---

## Phase B — Delivery preparation

### Task 6: readiness service, the single gate (R9, R17)

**Files:** Create `services/readiness.py`; Test `tests/logistics/test_readiness.py`.

- [ ] Create `logistics/flows.py` and `logistics/flow_steps.py` (section 4) with the `Intern` entry for Flux 01. Failing test: a vehicle whose destination has no entry evaluates to `ready: false` with blocker `flux_nedefinit`.
- [ ] `evaluate(vehicle_id) -> {ready: bool, blockers: [{kind, label, owner, eta, since}]}`. Kinds: `reparatie`, `tehnic`, `cosmetica`, `numere`, `accesoriu`, `fara_solicitare`, `flux_nedefinit`; only the kinds the car's flow declares are evaluated, plus `reparatie` for every flow.
- [ ] Table-driven failing tests, one per blocker kind and one all-green case. Pure read: no writes, no side effects.
- [ ] `mark_ready(vehicle_id, actor, position_id)`: re-evaluates, raises `MoveError('not_ready')` with the blocker list if any; otherwise in one transaction sets `predare = 'Pregătit de predare'`, moves the car to the given delivery-area position (tenant-validated like `_require_valid_bay`), history `ready_for_handover`, notifies the sales person.
- [ ] `sync_predare(vehicle_id)`: sets `Blocat` when a delivery request exists and blockers are open, `În așteptare` otherwise; never sets `Pregătit de predare` or `Predat`. Called after every write in Tasks 4, 7, 8.
- [ ] Green, commit `feat(logistics): readiness evaluation and ready gate`.

### Task 7: delivery request, date changes, provisional requests (R10, R11, R16)

**Files:** Create `repositories/delivery_request_repository.py`, `services/delivery.py`, `routes/delivery.py`; Test `tests/logistics/test_delivery_request.py`.

- [ ] `logistics_delivery_requests (id, vehicle_id, company_id, requested_by, sales_user_id, delivery_date, short_notice BOOLEAN, provisional BOOLEAN, status, warranty_start_date, plates_status, fiscal_cert_document_id, insurance_document_id, created_at, updated_at)`; `status` in `Solicitată`, `Reprogramată`, `Anulată`. One active request per vehicle.
- [ ] `POST /api/logistics/vehicles/<id>/delivery-request`: a `delivery_date` earlier than today + 2 days (D4) is **accepted** and returns `warnings: ['delivery_notice_short']`; the request row stores `short_notice = TRUE`, the history row records it, and the notification to Dispo and Logistics is titled as short notice. Failing test first: a same-day request returns 201 with the warning. Requires `etapa_parc` past `În tranzit`; with an open repair the request is stored as `provisional = TRUE` and creates no preparation tasks until the repair closes.
- [ ] On a firm request: set `sales_user_id` on the vehicle, create the preparation tasks from the car's `FLOWS` entry; for `Intern` these are `flow_step` `tech_check` (Service), `cosmetic` (Logistică, `depends_on_step = 'tech_check'`), `plates` (Logistică), `accessories_check` (Logistică, only when accessories exist), each with `due_at` derived from the delivery date. Notify Dispo and Logistics.
- [ ] `PATCH .../delivery-request/date`: updates the date, recomputes `short_notice` (warning again if inside 2 days), appends history `delivery_date_changed {old, new, reason}`, notifies Dispo and Logistics, re-derives task due dates. **Test: all blockers and task statuses are identical before and after.**
- [ ] Repair closing (Task 4) converts a provisional request to firm and creates the tasks.
- [ ] Green, commit `feat(logistics): delivery request with 2-day notice warning, provisional mode, date changes`.

### Task 8: technical check, cosmetics, plates and warranty, accessories (R12–R15)

**Files:** Modify `services/moves.py`, `services/delivery.py`, `routes/delivery.py`; Create `repositories/accessory_repository.py`; Test `tests/logistics/test_delivery_gates.py`, `test_accessories.py`.

- [ ] Dependency gate in `_build_patch`: a task whose `depends_on_step` task for the same vehicle is not `Finalizat` cannot move to `În lucru` or `Finalizat` → `MoveError('step_dependency_open')`. Covers cosmetics after technical check.
- [ ] `tech_check` failure uses the existing `Blocat` gate (responsible Service, next action = the problem) plus `eta`; notifies the sales person. Re-verification moves it back and on to `Finalizat`; only then is the `tehnic` blocker gone.
- [ ] Warranty: `PATCH .../delivery-request/warranty` restricted to members of the `Dispo` group (D6). The plates date is read from `warranty_start_date`; there is no separate plates date field. Test that the API exposes one date.
- [ ] Documents: fiscal certificate and insurance are uploaded as vehicle documents (types `certificat_fiscal`, `asigurare`) and linked on the request. `plates` → `Finalizat` gate requires both links and a warranty date → else `MoveError('plates_blocked')`; while either is missing, readiness shows `numere` with the missing items and the UI label "Numere blocate". Notify the sales person once when the block is first detected.
- [ ] Accessories: `logistics_delivery_accessories (id, request_id, vehicle_id, company_id, name, status, eta, checked_by, checked_at)`; `status` in `Comandat`, `Accesoriu nepregătit`, `În mașină`. Sales adds the list; Dispo, Logistics and Service are notified. Logistics sets each status; `Accesoriu nepregătit` notifies the sales person with the ETA. `accessories_check` → `Finalizat` requires every item `În mașină`.
- [ ] `sync_predare` after each write. Green, commit `feat(logistics): delivery gates for technical check, cosmetics, plates, accessories`.

### Task 9: mark ready (R17)

**Files:** Modify `routes/delivery.py`; Test `tests/logistics/test_mark_ready.py`.

- [ ] `POST /api/logistics/vehicles/<id>/ready {position_id}` → `readiness.mark_ready`. Logistics group only. 400 with the blocker list when not ready.
- [ ] Tests: each single open blocker rejects; all closed succeeds, moves the car, writes history; a date change after ready does not unset it; reopening a blocker (accessory set back to `Accesoriu nepregătit`, new CMR damage) drops `predare` back to `Blocat` through `sync_predare`.
- [ ] Guard every existing writer of `predare` (`update_vehicle` callers, import script excluded) so `Pregătit de predare` cannot be set outside `mark_ready`.
- [ ] Green, commit `feat(logistics): ready-for-handover action behind the readiness gate`.

---

## Phase C — Interface

### Task 10: reception on the yard

**Files:** `pages/Logistics/Kanban.tsx`, `components/ConfirmReceptionDialog.tsx`, new `components/ReceptionLookup.tsx`; tests alongside.

- [ ] VIN field (typed or scanned, 17 chars) calling the lookup; three outcomes shown plainly: in "Tranzit" → open reception; not found → "Recepționează în clarificare"; expected car absent → "Lipsă la descărcare" on its card.
- [ ] Mobile first: the yard is used on a phone. Two-tap maximum to open a reception from a scanned VIN.

### Task 11: Fișa mașinii → tab "Livrare"

**Files:** `pages/Logistics/VehicleDetail.tsx`, new `components/LivrareTab.tsx`, `api/logistics.ts`, `VehicleDetail.helpers.ts`; tests alongside.

- [ ] Sections: delivery request (date, provisional badge, "Preaviz sub 2 zile" warning shown before submit and on the saved request, change date with reason), blockers panel driven only by `readiness.evaluate` (kind, owner, ETA, since), documents and plates (warranty date read-only for non-Dispo, two document slots), accessories list, and the "Marchează gata de livrare" button, disabled with the blocker list as its explanation.
- [ ] Banner "Livrare blocată: reparație deschisă" when a CMR repair is open, with the claim status beside it.
- [ ] Gated (D7): users with only `can_request_delivery` get a route to the delivery surface for a vehicle (request, date, accessories list, documents) behind its own `Guard` flag; no Kanban, no register, no task moves. Sidebar entry shown only with the flag.
- [ ] Setări → Utilizatori: group editor for `Dispo`, `Logistică`, `Vânzări`, `Service` (D6).

### Task 12: register and dashboard

**Files:** `pages/Logistics/Parc.tsx`, `Parc.helpers.ts`, `Azi.tsx`, `routes/dashboard.py`, `repositories/dashboard_repository.py`; tests alongside.

- [ ] Parc register: blocker chips next to the `Predare` badge, a filter "Cu blocaje de livrare", and an "În clarificare" marker for unmatched receptions.
- [ ] Azi: counts for deliveries in the next 2 days with open blockers, short-notice requests, open CMR repairs, receptions in clarification.
- [ ] Kanban cards show `flow_step` and a lock icon when a dependency is open.

### Task 13: end-to-end verification

- [ ] One pytest scenario per path, driving only public routes: clean car from feed event to `Pregătit de predare`; damaged car (CMR, claim, provisional request, repair closed, then ready); unmatched VIN merged by a later feed event; missing car; failed technical check; missing fiscal certificate; accessory not ready with a date change that leaves the blocker open.
- [ ] Full suites green: `tests/logistics`, `npx vitest run`, `npm run build`.
- [ ] Update `docs/CHANGELOG.md` and add a short "Flux 01" section to `docs/USER_GUIDE.md`.

---

## Sequencing

Phase A can ship alone and already replaces the reception part of the Centralizator. The jarvis-alpha side is built separately from the contract file; it needs Tasks 3, 5 and 5c deployed, and until it ships the Parc "Tranzit" list is fed only by the existing simulate/import paths. Phase B depends on Task 1 and Task 4. Phase C tasks follow their backend task. Tasks 6 to 9 must merge in order. Flux 02 and 03 will reuse `flow_step`, the readiness service and the delivery request, and each is added as one more entry in `logistics/flows.py` (section 4), not as new branching code.
