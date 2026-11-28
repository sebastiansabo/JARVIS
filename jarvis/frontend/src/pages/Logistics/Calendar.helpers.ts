// Pure week/grouping/form logic for the Calendar tab, extracted out of
// Calendar.tsx so it can be unit-tested without mounting React
// (Calendar.helpers.test.ts). No side effects, no API imports -- just plain
// Date/object mapping over the already-fetched appointment list.
import type { CalendarAppointment, CreateTaskPayload } from '@/api/logistics'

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
