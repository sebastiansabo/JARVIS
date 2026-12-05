// Pure search/sort/filter mapping logic for the Parc register table,
// extracted out of Parc.tsx so it can be unit-tested without mounting React
// (Parc.helpers.test.ts). No side effects, no imports from '../../api' —
// just URLSearchParams <-> plain-object mapping and small derivations.
import type { ListVehiclesFilters, ParcSortDir, ParcVehicleRow } from '@/api/logistics'

export interface ParcFiltersState {
  q: string
  location_id: string // kept as the <select> string value; '' = "Toate"
  destinatie: string
  etapa: string
  predare: string
  sort: string
  dir: ParcSortDir
  /** Task 12: "Cu blocaje de livrare" — only delivery-blocked cars. */
  blocked: boolean
}

export const EMPTY_PARC_FILTERS: ParcFiltersState = {
  q: '',
  location_id: '',
  destinatie: '',
  etapa: '',
  predare: '',
  sort: '',
  dir: 'asc',
  blocked: false,
}

/** Read filters+sort back out of a querystring (e.g. `location.search`,
 * `?q=AW&etapa=%C3%8En+stoc&sort=comanda&dir=desc`) -- the "Back restores
 * filters + sort" requirement. Unknown/missing keys fall back to empty. */
export function parseParcFiltersFromSearch(search: string): ParcFiltersState {
  const params = new URLSearchParams(search)
  return {
    q: params.get('q') ?? '',
    location_id: params.get('location_id') ?? '',
    destinatie: params.get('destinatie') ?? '',
    etapa: params.get('etapa') ?? '',
    predare: params.get('predare') ?? '',
    sort: params.get('sort') ?? '',
    dir: params.get('dir') === 'desc' ? 'desc' : 'asc',
    blocked: params.get('blocked') === '1',
  }
}

/** The inverse: current filters+sort -> a URLSearchParams with only the
 * non-empty keys set (so the querystring stays clean, e.g. no `dir=asc` when
 * there's no `sort` to apply it to). Used both to sync the address bar and
 * to build the "preserve search/sort" link to the detail page. */
export function buildParcSearchParams(filters: ParcFiltersState): URLSearchParams {
  const params = new URLSearchParams()
  if (filters.q) params.set('q', filters.q)
  if (filters.location_id) params.set('location_id', filters.location_id)
  if (filters.destinatie) params.set('destinatie', filters.destinatie)
  if (filters.etapa) params.set('etapa', filters.etapa)
  if (filters.predare) params.set('predare', filters.predare)
  if (filters.sort) {
    params.set('sort', filters.sort)
    if (filters.dir === 'desc') params.set('dir', filters.dir)
  }
  if (filters.blocked) params.set('blocked', '1')
  return params
}

/** Filters-state -> the shape the API client/backend expects (location_id
 * coerced to a number; dir only sent alongside a sort column). */
export function toListVehiclesFilters(filters: ParcFiltersState): ListVehiclesFilters {
  const result: ListVehiclesFilters = {}
  if (filters.q) result.q = filters.q
  if (filters.location_id) result.location_id = Number(filters.location_id)
  if (filters.destinatie) result.destinatie = filters.destinatie
  if (filters.etapa) result.etapa = filters.etapa
  if (filters.predare) result.predare = filters.predare
  if (filters.sort) {
    result.sort = filters.sort
    result.dir = filters.dir
  }
  if (filters.blocked) result.blocked = true
  return result
}

/** Clicking a column header: same column -> flip direction; different
 * column -> that column, ascending. */
export function nextSort(
  current: Pick<ParcFiltersState, 'sort' | 'dir'>,
  column: string,
): { sort: string; dir: ParcSortDir } {
  if (current.sort !== column) return { sort: column, dir: 'asc' }
  return { sort: column, dir: current.dir === 'asc' ? 'desc' : 'asc' }
}

export interface LocationOption {
  id: number
  name: string
}

/** Distinct {id, name} pairs present in a set of rows, sorted by name --
 * used to populate the Locație filter dropdown from whatever's already
 * loaded (no separate /locations endpoint in this phase). Rows with no
 * location (location_id/locatie both null -- not yet positioned) are
 * excluded, since they can't be filtered on. */
export function distinctLocationOptions(rows: ParcVehicleRow[]): LocationOption[] {
  const byId = new Map<number, string>()
  for (const row of rows) {
    if (row.location_id != null && row.locatie) {
      byId.set(row.location_id, row.locatie)
    }
  }
  return Array.from(byId, ([id, name]) => ({ id, name })).sort((a, b) =>
    a.name.localeCompare(b.name),
  )
}

/** Fetch-client error shape is `{status, data: {error?}, message}` (see
 * api/client.ts ApiError) -- surface the backend's message, else the
 * generic Error message, else a RO fallback. Never throws. */
export function extractErrorMessage(err: unknown): string {
  if (err && typeof err === 'object') {
    const asRecord = err as { data?: unknown; message?: unknown }
    const data = asRecord.data
    if (data && typeof data === 'object' && 'error' in data) {
      const backendError = (data as { error?: unknown }).error
      if (backendError) return String(backendError)
    }
    if (typeof asRecord.message === 'string' && asRecord.message) {
      return asRecord.message
    }
  }
  return 'A apărut o eroare necunoscută.'
}

// ── Register next-task + doc-expiry column helpers ──

/** "<action> · <zi lună>" for the register's "Următorul task" column, or "—". */
export function nextTaskLabel(nextTask: ParcVehicleRow['next_task']): string {
  if (!nextTask || !nextTask.action) return '—'
  if (!nextTask.due_at) return nextTask.action
  const d = new Date(nextTask.due_at)
  const when = Number.isNaN(d.getTime())
    ? nextTask.due_at
    : d.toLocaleDateString('ro-RO', { day: '2-digit', month: 'short' })
  return `${nextTask.action} · ${when}`
}

/** Badge for the register's document-expiry column, or null when nothing expires.
 *  When the backend names the urgent document (doc_alert_label) the badge shows
 *  it ("RCA expirat") instead of a generic rollup. */
export function docAlertBadge(
  status: ParcVehicleRow['doc_alert'],
  label?: string | null,
): { label: string; variant: 'destructive' | 'secondary' } | null {
  const name = label?.trim()
  const named = name ? name.charAt(0).toUpperCase() + name.slice(1) : null
  if (status === 'expired') return { label: named ? `${named} expirat` : 'Document expirat', variant: 'destructive' }
  if (status === 'expiring') return { label: named ? `${named} expiră` : 'Document expiră', variant: 'secondary' }
  return null
}

/** Badge for the register's checklist-gate column (warning-only), or null when
 *  the destination checklist is complete. */
export function checklistBadge(
  remaining: number,
): { label: string; variant: 'secondary' } | null {
  if (!remaining || remaining < 1) return null
  const noun = remaining === 1 ? 'rămas' : 'rămase'
  return { label: `Checklist: ${remaining} ${noun}`, variant: 'secondary' }
}

export interface MarkerBadge {
  label: string
  variant: 'destructive' | 'outline'
}

/** Task 12: delivery markers shown next to the register's Predare badge — an
 *  "În clarificare" marker for an unmatched reception and a "Reparație" chip
 *  for an open CMR repair. The predare='Blocat' badge already signals a
 *  generic block, so these ADD the specific, register-visible reasons without
 *  re-deriving readiness kinds. Empty array when the car is clean. */
export function deliveryMarkerBadges(
  row: Pick<ParcVehicleRow, 'association_status' | 'has_open_cmr_repair'>,
): MarkerBadge[] {
  const badges: MarkerBadge[] = []
  if (row.association_status === 'În clarificare') {
    badges.push({ label: 'În clarificare', variant: 'outline' })
  }
  if (row.has_open_cmr_repair) {
    badges.push({ label: 'Reparație', variant: 'destructive' })
  }
  return badges
}
