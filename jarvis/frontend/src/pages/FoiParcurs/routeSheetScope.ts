import type { FoiContract } from '@/types/foiParcurs'
import type { StoredRouteSheet } from '@/api/foiParcurs'
import { naiveDate } from '@/lib/naiveDate'

// The (year, month) a session belongs to on its monthly Foaie de Parcurs. Mirrors
// the backend route_sheet_service._period so the on-screen listing and the stored/
// aggregated sheet agree: a CLOSED (returned) drive is bucketed by the date it was
// closed (return_datetime, else the returned_at stamp), so a drive taken out across
// a month boundary (out in November, returned in December) lands in December. A
// still-open drive (returned_at NULL) keeps its drive START month (departure, else
// created_at) until it actually closes — a planned return into the next month does
// not move it early. naiveDate reads the literal Y/M, matching the backend's month.
export function sessionPeriod(c: FoiContract): { year: number; month: number } {
  const d = c.returned_at
    ? (naiveDate(c.return_datetime) ?? naiveDate(c.returned_at) ?? new Date(c.created_at))
    : (naiveDate(c.departure_datetime) ?? new Date(c.created_at))
  return { year: d.getFullYear(), month: d.getMonth() + 1 }
}

// Whether a car's foaie should list/export its internal (company) drives. A
// finalized (locked) foaie is frozen — the cosmetic "Sesiuni interne" toggle must
// not change what it shows or exports, so a locked sheet always renders its
// complete content (internal included) regardless of the live toggle. Draft
// (Salvat) and not-yet-generated sheets follow the toggle as before.
export function showInternalForSheet(
  stored: StoredRouteSheet | undefined,
  includeInternal: boolean,
): boolean {
  if (stored?.status === 'finalizat') return true
  return includeInternal
}
