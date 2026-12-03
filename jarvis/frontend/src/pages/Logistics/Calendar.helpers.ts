// Pure week/grouping/form logic for the Calendar tab, extracted out of
// Calendar.tsx so it can be unit-tested without mounting React
// (Calendar.helpers.test.ts). No side effects, no API imports -- just plain
// Date/object mapping over the already-fetched appointment list.
import type { CalendarAppointment, CreateTaskPayload } from '@/api/logistics'
import type { TimeGridEvent } from '@/pages/Hub/TimeGrid'
import { naiveDate } from '@/lib/naiveDate'

/** Midnight-local Date for the day `date` falls on -- strips the
 * time-of-day component so later `setDate()` calendar-field arithmetic
 * starts from a clean base. */
function dateOnly(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate())
}

/** Midnight-local Date for the Monday of the week containing `date` --
 * JS's `getDay()` is 0 (Sun)..6 (Sat), so this normalizes to an ISO
 * week (Monday-first) by treating Sunday as day 7. Must stay in sync with
 * jarvis/logistics/routes/calendar.py::_current_week_bounds (same
 * Monday..Sunday week the backend defaults to). */
export function mondayOf(date: Date): Date {
  const d = dateOnly(date)
  const isoDay = d.getDay() === 0 ? 7 : d.getDay()
  d.setDate(d.getDate() - (isoDay - 1))
  return d
}

/** The 7 dates (Monday..Sunday) of the week starting at `monday`. Steps via
 * `setDate()` (calendar-field arithmetic), NOT by adding 24h-in-milliseconds
 * -- Romania observes DST, and its one 25-hour "fall back" day each autumn
 * would make a flat `+24h` land an hour short of the next local midnight,
 * misattributing that day's appointments to the wrong bucket. */
export function weekDates(monday: Date): Date[] {
  return Array.from({ length: 7 }, (_, i) => {
    const d = dateOnly(monday)
    d.setDate(d.getDate() + i)
    return d
  })
}

/** Shift a Monday-of-week date by whole weeks (negative = earlier) -- same
 * calendar-field (not millisecond) arithmetic as weekDates, for the same
 * DST-safety reason. */
export function addWeeks(monday: Date, deltaWeeks: number): Date {
  const d = dateOnly(monday)
  d.setDate(d.getDate() + deltaWeeks * 7)
  return d
}

/** `YYYY-MM-DD` in LOCAL time (never `toISOString()`, which is UTC and can
 * shift the date across midnight for timezones behind/ahead of UTC) --
 * this is the exact format the backend's `from`/`to` query params and
 * `day` field use (see list_appointments' docstring). */
export function toDateParam(date: Date): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

/** RO day heading, e.g. "luni, 24 noiembrie". */
export function formatDayHeading(date: Date): string {
  return date.toLocaleDateString('ro-RO', { weekday: 'long', day: 'numeric', month: 'long' })
}

/** RO week-range label for the nav header, e.g. "24 - 30 noiembrie 2026"
 * (or "24 noiembrie - 1 decembrie 2026" when the week spans two months). */
export function formatWeekRangeLabel(monday: Date): string {
  const sunday = dateOnly(monday)
  sunday.setDate(sunday.getDate() + 6)
  const sameMonth = monday.getMonth() === sunday.getMonth() && monday.getFullYear() === sunday.getFullYear()
  const startLabel = sameMonth
    ? String(monday.getDate())
    : monday.toLocaleDateString('ro-RO', { day: 'numeric', month: 'long' })
  const endLabel = sunday.toLocaleDateString('ro-RO', { day: 'numeric', month: 'long', year: 'numeric' })
  return `${startLabel} - ${endLabel}`
}

/** Group appointments by their `day` field into exactly the 7 buckets of
 * `week` (every day gets a key, even with zero appointments, so a caller
 * can render "Fără programări" without a membership check), each bucket
 * sorted by `time` ascending (nulls last, though list_appointments never
 * actually returns one). */
export function groupAppointmentsByDay(
  appointments: CalendarAppointment[],
  week: Date[],
): Record<string, CalendarAppointment[]> {
  const buckets: Record<string, CalendarAppointment[]> = {}
  for (const date of week) buckets[toDateParam(date)] = []

  for (const appt of appointments) {
    if (!(appt.day in buckets)) continue // outside the displayed week -- ignore
    buckets[appt.day].push(appt)
  }

  for (const key of Object.keys(buckets)) {
    buckets[key] = [...buckets[key]].sort((a, b) => {
      if (!a.time) return 1
      if (!b.time) return -1
      return a.time.localeCompare(b.time)
    })
  }
  return buckets
}

/** Distinct, sorted `resource` values present across a list of
 * appointments -- populates the "Toate resursele" filter dropdown. */
export function distinctResources(appointments: CalendarAppointment[]): string[] {
  const set = new Set<string>()
  for (const appt of appointments) {
    if (appt.resource) set.add(appt.resource)
  }
  return Array.from(set).sort((a, b) => a.localeCompare(b))
}

/** Narrow a list to one resource -- '' (Toate resursele) is a pass-through. */
export function filterAppointmentsByResource(
  appointments: CalendarAppointment[],
  resource: string,
): CalendarAppointment[] {
  if (!resource) return appointments
  return appointments.filter((appt) => appt.resource === resource)
}

// ── "Programare nouă" create-task dialog ────────────────────────────────

// Must stay in sync with the task.type enum in the design spec (§Global
// Constraints) / schema_logistics.py's logistics_tasks.type column.
export const NEW_APPOINTMENT_TYPES = ['Recepție', 'Îngrijire', 'Programare', 'Documente', 'Predare'] as const
export type NewAppointmentType = (typeof NEW_APPOINTMENT_TYPES)[number]

/** Raw <input>/<select> values for the create dialog -- `vehicleId` is a
 * string (what a controlled <select> hands back); see buildCreateTaskPayload
 * for the string -> number conversion. */
export interface NewAppointmentFormState {
  vehicleId: string
  action: string
  type: NewAppointmentType
  assignee: string
  dueAt: string // <input type="datetime-local"> raw value, e.g. "2026-12-05T10:00"
}

export const EMPTY_NEW_APPOINTMENT_FORM: NewAppointmentFormState = {
  vehicleId: '', action: '', type: 'Programare', assignee: '', dueAt: '',
}

/** The create dialog's own validation, mirrored client-side so the
 * "Creează" button disables itself instead of round-tripping to the server
 * just to learn a required field is missing (backend's create_task_route
 * enforces vehicle_id/action/type itself -- this is a UX head start, not a
 * replacement for it). `assignee` is optional. */
export function isNewAppointmentFormValid(form: NewAppointmentFormState): boolean {
  return (
    form.vehicleId.trim().length > 0 &&
    form.action.trim().length > 0 &&
    form.type.trim().length > 0 &&
    form.dueAt.trim().length > 0
  )
}

/** Build the `POST /api/logistics/tasks` body -- call only once
 * `isNewAppointmentFormValid` is true. `assignee` is omitted entirely when
 * blank (rather than sent as an empty string) so the backend's resource
 * derivation falls back to type-only, matching how an un-set assignee
 * behaves everywhere else in the app. */
export function buildCreateTaskPayload(form: NewAppointmentFormState): CreateTaskPayload {
  const payload: CreateTaskPayload = {
    vehicle_id: Number(form.vehicleId.trim()),
    action: form.action.trim(),
    type: form.type,
    due_at: form.dueAt.trim(),
  }
  const assignee = form.assignee.trim()
  if (assignee) payload.assignee = assignee
  return payload
}

// ── Zi/Săptămână/Lună view model ──
// A single `anchor` Date persists across view changes; each helper is a pure
// function of (view, anchor). Day/week feed the Hub TimeGrid; month feeds a
// local month grid (MonthCalendar is FoiParcurs-coupled, not reused).

export type CalView = 'day' | 'week' | 'month'

/** The `from`/`to` (YYYY-MM-DD) range the Calendar requests for a view —
 * day: that day; week: Monday..Sunday; month: 1st..last. */
export function viewRange(view: CalView, anchor: Date): { from: string; to: string } {
  if (view === 'day') {
    const d = toDateParam(anchor)
    return { from: d, to: d }
  }
  if (view === 'week') {
    const monday = mondayOf(anchor)
    const sunday = dateOnly(monday)
    sunday.setDate(sunday.getDate() + 6)
    return { from: toDateParam(monday), to: toDateParam(sunday) }
  }
  const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1)
  const last = new Date(anchor.getFullYear(), anchor.getMonth() + 1, 0)
  return { from: toDateParam(first), to: toDateParam(last) }
}

/** Day columns for the TimeGrid: 1 (day), the 7 week days, or [] (month uses
 * its own grid). */
export function dayColsFor(view: CalView, anchor: Date): Date[] {
  if (view === 'day') return [dateOnly(anchor)]
  if (view === 'week') return weekDates(mondayOf(anchor))
  return []
}

/** Move the anchor by one view-unit (day ±1, week ±7, month ±1). Month shift
 * clamps the day to the target month's length, so e.g. Jan 31 +1 → Feb 28,
 * never overflowing into March. */
export function shiftAnchor(view: CalView, anchor: Date, dir: -1 | 1): Date {
  if (view === 'day') {
    const d = dateOnly(anchor)
    d.setDate(d.getDate() + dir)
    return d
  }
  if (view === 'week') {
    const d = dateOnly(anchor)
    d.setDate(d.getDate() + dir * 7)
    return d
  }
  const target = new Date(anchor.getFullYear(), anchor.getMonth() + dir, 1)
  const daysInTarget = new Date(target.getFullYear(), target.getMonth() + 1, 0).getDate()
  target.setDate(Math.min(anchor.getDate(), daysInTarget))
  return target
}

/** Header label for the current view/anchor. */
export function rangeLabel(view: CalView, anchor: Date): string {
  if (view === 'day') return formatDayHeading(anchor)
  if (view === 'week') return formatWeekRangeLabel(mondayOf(anchor))
  return anchor.toLocaleDateString('ro-RO', { month: 'long', year: 'numeric' })
}

const TYPE_COLORS: Record<string, string> = {
  'Recepție': 'bg-blue-100 text-blue-700',
  'Îngrijire': 'bg-amber-100 text-amber-700',
  'Programare': 'bg-violet-100 text-violet-700',
  'Documente': 'bg-slate-100 text-slate-700',
  'Predare': 'bg-emerald-100 text-emerald-700',
}

/** Tailwind block color for an appointment type (fallback: muted). */
export function typeColor(type: string): string {
  return TYPE_COLORS[type] ?? 'bg-muted text-foreground'
}

// The Hub TimeGrid only renders an hour-grid between HOUR_START (07:00) and
// HOUR_END (19:00) and clamps anything outside it — which would make a late
// deadline (e.g. 23:00) show a backwards "23:00–19:00" label and push an early
// one up to 07:00. A deadline outside that window therefore goes to the all-day
// band (startMin null) instead, with its time kept in the subtitle.
const GRID_START_MIN = 7 * 60
const GRID_END_MIN = 19 * 60

/** Map a point-deadline appointment to a TimeGridEvent: a 30-min block at its
 * due time (when that time sits inside the grid's 07:00–19:00 window), else the
 * all-day band (startMin null) — including untimed appointments. */
export function appointmentToEvent(appt: CalendarAppointment): TimeGridEvent {
  const d = appt.time ? naiveDate(appt.time) : null
  const rawMin = d ? d.getHours() * 60 + d.getMinutes() : null
  const inGrid = rawMin != null && rawMin >= GRID_START_MIN && rawMin < GRID_END_MIN
  const startMin = inGrid ? rawMin : null
  const endMin = inGrid ? rawMin! + 30 : null
  const timeLabel = d ? `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` : null
  const subtitle = [
    startMin == null ? timeLabel : null, // band events lose their grid position → keep the time here
    appt.vehicle_model,
    appt.order_ref,
  ].filter(Boolean).join(' · ')
  return {
    id: appt.id,
    dayKey: appt.day,
    startMin,
    endMin,
    color: typeColor(appt.type),
    title: appt.title,
    subtitle: subtitle || undefined,
    draggable: false,
  }
}

/** The 6×7 Monday-first date frame covering `anchor`'s month (leading/trailing
 * days of adjacent months fill the edges). */
export function monthGridWeeks(anchor: Date): Date[][] {
  const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1)
  const start = mondayOf(first)
  return Array.from({ length: 6 }, (_, w) =>
    Array.from({ length: 7 }, (_, i) => {
      const d = dateOnly(start)
      d.setDate(d.getDate() + w * 7 + i)
      return d
    }),
  )
}
