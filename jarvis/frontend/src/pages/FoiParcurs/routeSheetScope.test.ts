import { describe, it, expect } from 'vitest'
import { sessionPeriod, showInternalForSheet } from './routeSheetScope'
import type { FoiContract } from '@/types/foiParcurs'
import type { StoredRouteSheet } from '@/api/foiParcurs'

const s = (o: Partial<FoiContract>): FoiContract => o as FoiContract
const sheet = (o: Partial<StoredRouteSheet>): StoredRouteSheet => o as StoredRouteSheet

describe('sessionPeriod', () => {
  it('buckets a closed boundary-spanning drive by its return (close) month', () =>
    // Out Nov 27, returned Dec 2 → December.
    expect(sessionPeriod(s({
      departure_datetime: '2026-11-27T12:00:00',
      return_datetime: '2026-12-02T12:00:00',
      returned_at: '2026-12-02T14:30:00+00:00',
    }))).toEqual({ year: 2026, month: 12 }))

  it('keeps an open drive in its departure month despite a planned next-month return', () =>
    expect(sessionPeriod(s({
      departure_datetime: '2026-11-27T12:00:00',
      return_datetime: '2026-12-02T12:00:00',
      returned_at: null,
      created_at: '2026-11-27T10:00:00',
    }))).toEqual({ year: 2026, month: 11 }))

  it('falls back to the returned_at stamp when return_datetime is missing', () =>
    expect(sessionPeriod(s({
      departure_datetime: '2026-11-27T12:00:00',
      return_datetime: null,
      returned_at: '2026-12-01T09:00:00+00:00',
    }))).toEqual({ year: 2026, month: 12 }))

  it('falls back to created_at when no drive/return dates exist', () =>
    expect(sessionPeriod(s({
      departure_datetime: null, return_datetime: null, returned_at: null,
      created_at: '2026-07-15T09:30:00',
    }))).toEqual({ year: 2026, month: 7 }))
})

describe('showInternalForSheet', () => {
  it('a locked (finalizat) foaie always shows internal, ignoring the toggle = off', () =>
    expect(showInternalForSheet(sheet({ status: 'finalizat' }), false)).toBe(true))

  it('a locked foaie shows internal with the toggle on too', () =>
    expect(showInternalForSheet(sheet({ status: 'finalizat' }), true)).toBe(true))

  it('a draft (Salvat) foaie follows the toggle = off', () =>
    expect(showInternalForSheet(sheet({ status: 'draft' }), false)).toBe(false))

  it('a draft foaie follows the toggle = on', () =>
    expect(showInternalForSheet(sheet({ status: 'draft' }), true)).toBe(true))

  it('no stored sheet yet follows the toggle', () =>
    expect(showInternalForSheet(undefined, false)).toBe(false))
})
