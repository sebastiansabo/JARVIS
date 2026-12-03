import { describe, it, expect } from 'vitest'
import {
  mondayOf,
  weekDates,
  addWeeks,
  toDateParam,
  formatDayHeading,
  formatWeekRangeLabel,
  groupAppointmentsByDay,
  distinctResources,
  filterAppointmentsByResource,
  NEW_APPOINTMENT_TYPES,
  EMPTY_NEW_APPOINTMENT_FORM,
  isNewAppointmentFormValid,
  buildCreateTaskPayload,
  type NewAppointmentFormState,
} from './Calendar.helpers'
import type { CalendarAppointment } from '@/api/logistics'

const appt = (overrides: Partial<CalendarAppointment>): CalendarAppointment => ({
  id: 1,
  title: 'Programare RAR',
  type: 'Programare',
  vehicle_model: 'Skoda Octavia',
  order_ref: 'AW-1001',
  day: '2026-11-24',
  time: '2026-11-24T09:00:00',
  resource: 'Logistică · Programare',
  ...overrides,
})

describe('mondayOf', () => {
  it('returns the same Monday for any day within that week', () => {
    // 2026-11-24 is a Tuesday; the week's Monday is 2026-11-23.
    const tuesday = new Date(2026, 10, 24)
    const sunday = new Date(2026, 10, 29)
    expect(toDateParam(mondayOf(tuesday))).toBe('2026-11-23')
    expect(toDateParam(mondayOf(sunday))).toBe('2026-11-23')
  })

  it('treats a Monday itself as its own week start', () => {
    const monday = new Date(2026, 10, 23)
    expect(toDateParam(mondayOf(monday))).toBe('2026-11-23')
  })
})

describe('weekDates', () => {
  it('returns 7 consecutive dates starting at the given Monday', () => {
    const monday = new Date(2026, 10, 23)
    const dates = weekDates(monday)
    expect(dates).toHaveLength(7)
    expect(dates.map(toDateParam)).toEqual([
      '2026-11-23', '2026-11-24', '2026-11-25', '2026-11-26',
      '2026-11-27', '2026-11-28', '2026-11-29',
    ])
  })
})

describe('addWeeks', () => {
  it('shifts forward and backward by whole weeks', () => {
    const monday = new Date(2026, 10, 23)
    expect(toDateParam(addWeeks(monday, 1))).toBe('2026-11-30')
    expect(toDateParam(addWeeks(monday, -1))).toBe('2026-11-16')
    expect(toDateParam(addWeeks(monday, 0))).toBe('2026-11-23')
  })
})

describe('formatDayHeading', () => {
  it('formats a RO weekday + day + month', () => {
    const heading = formatDayHeading(new Date(2026, 10, 24)).toLowerCase()
    expect(heading).toContain('noiembrie')
  })
})

describe('formatWeekRangeLabel', () => {
  it('formats a same-month week as "D - D month year"', () => {
    const label = formatWeekRangeLabel(new Date(2026, 10, 23))
    expect(label.toLowerCase()).toContain('noiembrie')
    expect(label).toContain('2026')
  })

  it('formats a week spanning two months with both month names', () => {
    // Monday 2026-11-30 .. Sunday 2026-12-06
    const label = formatWeekRangeLabel(new Date(2026, 10, 30)).toLowerCase()
    expect(label).toContain('noiembrie')
    expect(label).toContain('decembrie')
  })
})

describe('groupAppointmentsByDay', () => {
  const monday = new Date(2026, 10, 23)
  const week = weekDates(monday)

  it('buckets every week day even with zero appointments', () => {
    const grouped = groupAppointmentsByDay([], week)
    expect(Object.keys(grouped)).toEqual(week.map(toDateParam))
    expect(Object.values(grouped).every((bucket) => bucket.length === 0)).toBe(true)
  })

  it('groups appointments into their own day, sorted by time ascending', () => {
    const late = appt({ id: 1, day: '2026-11-24', time: '2026-11-24T14:00:00' })
    const early = appt({ id: 2, day: '2026-11-24', time: '2026-11-24T09:00:00' })
    const otherDay = appt({ id: 3, day: '2026-11-25', time: '2026-11-25T10:00:00' })

    const grouped = groupAppointmentsByDay([late, early, otherDay], week)

    expect(grouped['2026-11-24'].map((a) => a.id)).toEqual([2, 1])
    expect(grouped['2026-11-25'].map((a) => a.id)).toEqual([3])
    expect(grouped['2026-11-26']).toEqual([])
  })

  it('drops an appointment whose day falls outside the displayed week', () => {
    const outside = appt({ id: 99, day: '2026-12-25' })
    const grouped = groupAppointmentsByDay([outside], week)
    expect(Object.values(grouped).flat()).toEqual([])
  })
})

describe('distinctResources', () => {
  it('returns distinct, sorted resource labels', () => {
    const appointments = [
      appt({ resource: 'Service · Îngrijire' }),
      appt({ resource: 'Logistică · Programare' }),
      appt({ resource: 'Service · Îngrijire' }),
    ]
    expect(distinctResources(appointments)).toEqual(['Logistică · Programare', 'Service · Îngrijire'])
  })

  it('ignores an empty resource string', () => {
    expect(distinctResources([appt({ resource: '' })])).toEqual([])
  })
})

describe('filterAppointmentsByResource', () => {
  const appointments = [
    appt({ id: 1, resource: 'Logistică · Programare' }),
    appt({ id: 2, resource: 'Service · Îngrijire' }),
  ]

  it('passes everything through for an empty filter ("Toate resursele")', () => {
    expect(filterAppointmentsByResource(appointments, '')).toHaveLength(2)
  })

  it('narrows to an exact resource match', () => {
    expect(filterAppointmentsByResource(appointments, 'Service · Îngrijire').map((a) => a.id)).toEqual([2])
  })
})

describe('NEW_APPOINTMENT_TYPES', () => {
  it('has exactly the 5 task-type enum values', () => {
    expect(NEW_APPOINTMENT_TYPES).toEqual(['Recepție', 'Îngrijire', 'Programare', 'Documente', 'Predare'])
  })
})

describe('isNewAppointmentFormValid / buildCreateTaskPayload', () => {
  const validForm: NewAppointmentFormState = {
    vehicleId: '7', action: 'Programare RAR', type: 'Programare',
    assignee: 'Logistică', dueAt: '2026-12-05T10:00',
  }

  it('is invalid when empty', () => {
    expect(isNewAppointmentFormValid(EMPTY_NEW_APPOINTMENT_FORM)).toBe(false)
  })

  it('is invalid when any required field is missing', () => {
    expect(isNewAppointmentFormValid({ ...validForm, vehicleId: '' })).toBe(false)
    expect(isNewAppointmentFormValid({ ...validForm, action: '  ' })).toBe(false)
    expect(isNewAppointmentFormValid({ ...validForm, dueAt: '' })).toBe(false)
  })

  it('is valid with assignee blank (optional field)', () => {
    expect(isNewAppointmentFormValid({ ...validForm, assignee: '' })).toBe(true)
  })

  it('builds the create-task payload with vehicle_id coerced to a number', () => {
    expect(buildCreateTaskPayload(validForm)).toEqual({
      vehicle_id: 7, action: 'Programare RAR', type: 'Programare',
      due_at: '2026-12-05T10:00', assignee: 'Logistică',
    })
  })

  it('omits assignee entirely when blank', () => {
    const payload = buildCreateTaskPayload({ ...validForm, assignee: '  ' })
    expect(payload.assignee).toBeUndefined()
    expect('assignee' in payload).toBe(false)
  })
})

// ── Zi/Săptămână/Lună view helpers ──
import {
  viewRange,
  dayColsFor,
  shiftAnchor,
  rangeLabel,
  appointmentToEvent,
  monthGridWeeks,
} from './Calendar.helpers'

const mkAppt = (over: Partial<CalendarAppointment> = {}): CalendarAppointment => ({
  id: 1, title: 'Recepție AW-1', type: 'Recepție', vehicle_model: 'Audi A4',
  order_ref: 'AW-1', day: '2026-12-02', time: '2026-12-02T09:30:00', resource: 'Logistică',
  ...over,
})

describe('viewRange', () => {
  it('day → both bounds the same day', () => {
    expect(viewRange('day', new Date(2026, 11, 15))).toEqual({ from: '2026-12-15', to: '2026-12-15' })
  })
  it('week → Monday..Sunday (Wed 2 Dec 2026 → 30 Nov..6 Dec)', () => {
    expect(viewRange('week', new Date(2026, 11, 2))).toEqual({ from: '2026-11-30', to: '2026-12-06' })
  })
  it('month → first..last of month', () => {
    expect(viewRange('month', new Date(2026, 11, 15))).toEqual({ from: '2026-12-01', to: '2026-12-31' })
  })
})

describe('dayColsFor', () => {
  it('returns 1 (day), 7 (week), 0 (month) columns', () => {
    expect(dayColsFor('day', new Date(2026, 11, 15))).toHaveLength(1)
    expect(dayColsFor('week', new Date(2026, 11, 15))).toHaveLength(7)
    expect(dayColsFor('month', new Date(2026, 11, 15))).toHaveLength(0)
  })
})

describe('shiftAnchor', () => {
  it('day ±1 and week ±7', () => {
    expect(toDateParam(shiftAnchor('day', new Date(2026, 11, 15), 1))).toBe('2026-12-16')
    expect(toDateParam(shiftAnchor('week', new Date(2026, 11, 15), -1))).toBe('2026-12-08')
  })
  it('month shift never overflows the day (Jan 31 +1 → February, not March)', () => {
    const next = shiftAnchor('month', new Date(2027, 0, 31), 1)
    expect(next.getMonth()).toBe(1) // February
  })
})

describe('appointmentToEvent', () => {
  it('maps a timed appointment to startMin/endMin (+30) at its due time', () => {
    const e = appointmentToEvent(mkAppt())
    expect(e.dayKey).toBe('2026-12-02')
    expect(e.startMin).toBe(570) // 09:30
    expect(e.endMin).toBe(600)
    expect(e.title).toBe('Recepție AW-1')
  })
  it('puts an untimed appointment in the all-day band (startMin null)', () => {
    expect(appointmentToEvent(mkAppt({ time: null })).startMin).toBeNull()
  })
  it('routes an out-of-window deadline (before 07:00 / from 19:00) to the all-day band, keeping its time in the subtitle', () => {
    const early = appointmentToEvent(mkAppt({ time: '2026-12-02T06:00:00' }))
    expect(early.startMin).toBeNull()
    expect(early.subtitle).toContain('06:00')
    const late = appointmentToEvent(mkAppt({ time: '2026-12-02T23:00:00' }))
    expect(late.startMin).toBeNull()
    expect(late.subtitle).toContain('23:00')
  })
})

describe('monthGridWeeks', () => {
  it('returns a 6×7 frame that contains the 1st and last of the month', () => {
    const weeks = monthGridWeeks(new Date(2026, 11, 15))
    expect(weeks).toHaveLength(6)
    expect(weeks.every((w) => w.length === 7)).toBe(true)
    const keys = weeks.flat().map(toDateParam)
    expect(keys).toContain('2026-12-01')
    expect(keys).toContain('2026-12-31')
  })
})

describe('rangeLabel', () => {
  it('month → month name + year', () => {
    expect(rangeLabel('month', new Date(2026, 11, 15)).toLowerCase()).toContain('decembrie')
  })
})
