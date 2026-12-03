# JARVIS Parc Calendar — Zi/Săptămână/Lună views Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Replace the week-only agenda-list logistics Calendar with a Zi/Săptămână/Lună view switcher mirroring the Foi de Parcurs / Hub grid, reusing the shared `TimeGrid` for day/week.

**Architecture:** Frontend-only. A `usePersistedState` view ('day'|'week'|'month') drives the date range sent to the existing `GET /api/logistics/calendar` (already accepts `from`/`to`), the day columns for the Hub `TimeGrid` (day/week), and a lightweight month grid (month — `MonthCalendar` is FoiParcurs-coupled, so not reused). Appointments are point deadlines (`due_at`), mapped to short `TimeGridEvent` blocks; untimed ones go in the all-day band. Read + the existing "Programare nouă" create dialog; no drag-reschedule.

**Tech Stack:** React + TanStack Query; `@/pages/Hub/TimeGrid` (`TimeGridEvent`); `usePersistedState` from `@/lib/utils`; existing `logisticsApi.getCalendar`.

**Spec:** this document (short design below).

## Short design

- **Decisions (user-approved):** mirror the Hub/FoiParcurs grid; views **Zi/Săptămână/Lună** (no An this phase); **read + create**, no drag; no backend change (range already supported).
- **Views:**
  - *Zi* — `TimeGrid` with one day column; range `[day, day]`.
  - *Săptămână* — `TimeGrid` with the 7 Monday..Sunday columns; range `[monday, sunday]`.
  - *Lună* — a 6×7 month grid of day cells, each listing that day's appointment chips; range `[firstOfMonth, lastOfMonth]`.
- **Event mapping:** `appointmentToEvent(appt)` → `TimeGridEvent` with `dayKey = appt.day`, `startMin` from `appt.time` (null → all-day band), `endMin = startMin + 30`, `color` by `appt.type`, `title = appt.title`, `subtitle` = vehicle/order_ref. Not draggable.
- **Preserved:** resource filter, the "Programare nouă" dialog (opened standalone and via `TimeGrid.onSlotAdd`, prefilling the slot's date/time), tenant scope (`scope` passed to `getCalendar`).
- **Non-goals:** An (year) view; drag-to-reschedule; backend changes.

## Global Constraints

- Frontend tests via `npx vitest run`; production build via `npm run build` (tsc + vite) must stay clean.
- Romanian UI copy; view labels exactly `Zi` / `Săptămână` / `Lună`.
- Reuse `TimeGrid` as-is (no edits to the shared component).

## Review Focus

- **Untimed appointment** (`time === null`) → rendered in the all-day band (null `startMin`), never crashes the minutes math. *(Task A)*
- **Month boundary** — the month grid includes leading/trailing days of adjacent months in the 6-week frame but only in-month days own their appointments; an appointment on the 1st/31st lands in the right cell. *(Task A)*
- **View switch keeps the anchor day** — switching Zi→Lună→Săptămână around the same date keeps showing the same period, not jumping to today. *(Task A: `shiftAnchor`/range are pure functions of (view, anchor).)*
- **DST week** — the 7 week columns step by calendar day (reuse existing `weekDates`, which already handles Romania's 25-hour fall-back day). *(Task B reuses `weekDates`.)*
- **Empty range** — a day/week/month with no appointments shows an empty grid/month, not an error. *(Task B)*

---

### Task A: View helpers (pure)

**Files:**
- Modify: `jarvis/frontend/src/pages/Logistics/Calendar.helpers.ts`
- Test: `jarvis/frontend/src/pages/Logistics/Calendar.helpers.test.ts`

**Interfaces:**
- Produces:
  - `type CalView = 'day' | 'week' | 'month'`
  - `viewRange(view: CalView, anchor: Date): { from: string; to: string }` — ISO `YYYY-MM-DD` bounds (day: [anchor,anchor]; week: [mondayOf,+6]; month: [1st, last]).
  - `dayColsFor(view: CalView, anchor: Date): Date[]` — day: [anchor]; week: the 7 `weekDates`; month: `[]`.
  - `shiftAnchor(view: CalView, anchor: Date, dir: -1 | 1): Date` — day ±1, week ±7, month ±1 (calendar-field).
  - `rangeLabel(view: CalView, anchor: Date): string` — header label (day: `formatDayHeading`; week: `formatWeekRangeLabel`; month: `"decembrie 2026"`).
  - `appointmentToEvent(appt: CalendarAppointment): TimeGridEvent` — mapping above; `typeColor(type)` for the Tailwind color.
  - `monthGridWeeks(anchor: Date): Date[][]` — 6 weeks × 7 Monday-first dates covering the month.

- [ ] **Step 1: Write failing tests** for: `viewRange('day', d)` both bounds equal d; `viewRange('week', d)` = Monday..Sunday; `viewRange('month', 2026-12-15)` = `2026-12-01`..`2026-12-31`; `dayColsFor` lengths 1/7/0; `shiftAnchor('month', 2026-12-31, 1)` stays in Jan (no overflow to Feb — assert month is January); `appointmentToEvent` maps a timed appt to numeric `startMin`/`endMin=startMin+30` and an untimed (`time:null`) to `startMin:null`; `monthGridWeeks` returns 6×7 and contains the 1st and last of the month.
- [ ] **Step 2: Run to verify they fail** — `npx vitest run src/pages/Logistics/Calendar.helpers.test.ts`.
- [ ] **Step 3: Implement the helpers** in `Calendar.helpers.ts`, reusing `mondayOf`/`weekDates`/`toDateParam`/`formatDayHeading`/`formatWeekRangeLabel`. Minutes-of-day parsed from `appt.time` via `naiveDate` or local Date getHours/getMinutes.
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(logistics): Calendar view helpers (range/dayCols/event-map/month-grid)`.

---

### Task B: Calendar view switcher + grid

**Files:**
- Modify: `jarvis/frontend/src/pages/Logistics/Calendar.tsx`
- Test: `jarvis/frontend/src/pages/Logistics/Calendar.test.tsx`

**Interfaces:**
- Consumes: Task A helpers; `TimeGrid` (`@/pages/Hub/TimeGrid`); `usePersistedState('logistics-cal-view','week')`; `logisticsApi.getCalendar({from,to}, scope)`.
- Produces: `ParcCalendar` renders a `[Zi][Săptămână][Lună]` switcher + prev/Azi/next bound to `shiftAnchor`; Zi/Săptămână render `<TimeGrid dayCols=… events=…>`; Lună renders the month grid; the resource filter + "Programare nouă" dialog stay.

- [ ] **Step 1: Write failing component test** `Calendar.test.tsx`: mock `logisticsApi.getCalendar` to resolve appointments; render `<ParcCalendar/>` (QueryClient + MemoryRouter); assert the week grid shows an appointment title; `fireEvent.mouseDown` the `Lună` tab → the month grid shows the appointment's day cell; `fireEvent.mouseDown` the `Zi` tab → single-day view renders. (Radix-free switcher: if the switcher is buttons, use `fireEvent.click`.)
- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement** — add view state, derive `range`/`dayCols` from the helpers, feed `TimeGrid` for day/week and the month grid for month, wire prev/next/Azi to `shiftAnchor`/`today`, keep the create dialog (open via button and `TimeGrid.onSlotAdd` prefilling date/time). Keep `scope`.
- [ ] **Step 4: Run to verify it passes**, then `npx vitest run src/pages/Logistics/` and `npm run build` clean.
- [ ] **Step 5: Commit** — `feat(logistics): Calendar Zi/Săptămână/Lună views (TimeGrid grid, replaces week agenda)`.
