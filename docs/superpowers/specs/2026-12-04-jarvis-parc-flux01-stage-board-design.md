# JARVIS Parc — Flux 01 Stage Board — Design

**Date:** 2026-12-04 · **Status:** awaiting approval
**Context:** Flux 01 engine (Tasks 1–9) is live in prod (main=staging=9030b9ca1). The
current Kanban is a GENERIC task board (De făcut/În lucru/Blocat/Finalizat) and does
not represent the documented process (PDF `JARVIS_Parc_Flux_01_Masina_Noua_Client_
Direct.pdf`, 2 pages). This adds a process-stage board as the primary Parc view.

## Intent / why
Operators (yard, Dispo, Sales, Service) should SEE the Flux 01 process on the board —
cars flowing left→right through the diagram's stages — instead of a generic task list.
The business engine already implements the process (R1–R17); this is a VIEW over it.

## Goals
- A **6-column stage board** as the **primary Parc view**, cars as cards, reading
  left→right exactly like the process diagram.
- The board is a **derived, read-only reflection of the engine** — a car's column is
  computed from existing state; it advances only through the existing gates.
- Cards show the owning role + blocker/reception chips.
- Add the **Predat** terminus: a "Marchează predat" action + a `Livrat client`
  outbound event (Dispo status "Livrare Client"), mirroring reception's `Livrat dealer`.

## Non-goals
- No drag-to-advance (advancing is what the gates already enforce; a draggable board
  would be a second, conflicting mover).
- No new workflow engine; no change to the existing gates/readiness logic.
- Inbound realign to the real Dispo statuses (Curtici>Dealer/Solicitat) is SEPARATE.

## Anti-goals (what makes it wrong even if it "works")
- A car appearing in two columns at once.
- Cards flickering through non-resting states.
- Duplicating process logic in the UI instead of deriving from the engine.

## Constraints
- Derive each stage from EXISTING data — **no new DB columns**: `etapa_parc`, `predare`,
  `has_open_cmr_repair`, the active delivery request, reception-confirmed, and the open
  reception task's status.
- Tenant scope identical to the register/board (`company_scope_clause`, own-company +
  Toate Companiile).
- Romanian labels with diacritics, defined once; no SQL in services/routes.

## Approaches considered
1. **4 coarse columns + blocker chips** — cleanest derivation, prep detail on the card.
   Rejected: owner wants the process stages visible as columns.
2. **6 fine derived columns (CHOSEN)** — matches the diagram's boxes; each column is a
   real *resting* state so no flicker; damage is its own column.
3. **Drag-to-advance board** — rejected: conflicts with the authoritative gates.

Interaction model: **derived read-only** (chosen) vs drag-to-advance (rejected).

## The design (decided)

### Columns (left→right), each derived from existing state
| # | Column | Derivation |
|---|---|---|
| 1 | **În tranzit** | `etapa='În tranzit'` — not yet received (on the way, or arrived and being evaluated by Logistics after unload: that evaluation is the *transition into* Recepționat, not a separate column). Chip `Recepție deschisă / Lipsă` for a blocked/missing reception task; chip shows ETA |
| 2 | **Recepționat** | reception confirmed → received at dealer (`Livrat dealer` sent): `etapa != 'În tranzit'`, no open CMR repair, no active delivery request. Chip `În clarificare` if `association_status='În clarificare'` |
| 3 | **Daună / Reparație** | received + `has_open_cmr_repair` (a CMR repair still open). Chip = claim status |
| 4 | **În pregătire livrare** | received, no open repair, an active delivery request exists → prep underway. Chips: `tehnic/cosmetică/numere/accesoriu` (+ `preaviz sub 2 zile` if short-notice) |
| 5 | **Pregătit de predare** | `predare='Pregătit de predare'` |
| 6 | **Predat** | `predare='Predat'` (→ `Livrat client` outbound, Dispo "Livrare Client") |

"Received" = `etapa_parc != 'În tranzit'`. A car has at most one column (evaluated in
order 6→1, first match wins: Predat > Pregătit > Daună(repair) > În pregătire(request) >
Recepție > În tranzit).

### How a card advances (all EXISTING gates, board only reflects)
- În tranzit → Recepție: reception confirm (`Livrat dealer` enqueued).
- Recepție/Daună → În pregătire livrare: Sales delivery request (firm).
- Daună → Recepție/În pregătire: Service closes the CMR repair.
- În pregătire → Pregătit: `mark_ready` (all blockers closed).
- Pregătit → **Predat**: NEW `mark_delivered` → `predare='Predat'` + `Livrat client`
  outbound (Dispo "Livrare Client"), Logistică-group, history `delivered_to_client`.

### Card contents
Model · order_ref/VIN · owning role (from the open blocker's owner or the stage) ·
blocker/reception chips. Click → the Fișă (and the relevant action: reception dialog,
delivery request, mark-ready, mark-delivered) — no drag.

### Placement
New stage board = the **primary** operational Parc view (a new tab, e.g. "Flux" /
"Proces", or it replaces the current "Status" Kanban tab as default). The existing
task-Kanban moves to an **"Activități"** view for task-level work. (Exact tab wiring =
builder's call, defaulting to a new "Flux" tab shown first.)

## What's left to the builder
- Backend: one derived-stage endpoint (`GET /api/logistics/stages` → cars grouped into
  the 6 columns with their chips), company-scoped, no SQL in the route. `mark_delivered`
  action + `Livrat client` outbound event (mirror `mark_ready`/reception enqueue).
- Frontend: the 6-column board + car card, reusing the register/readiness data; tab wiring.
- Reuse the readiness blocker kinds + the `flow_steps` constants; mirror enum labels in
  `api/logistics.ts`.
- Tests: pytest for the stage derivation (one car per column + edge: damaged-with-request
  stays in Daună) + `mark_delivered`/outbound; vitest for the board grouping helper.
