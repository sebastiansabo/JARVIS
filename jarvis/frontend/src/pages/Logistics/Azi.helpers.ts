// Pure mapping/derivation logic for the Azi (today) dashboard tab,
// extracted out of Azi.tsx so it can be unit-tested without mounting React
// (Azi.helpers.test.ts). No side effects, no API imports -- just plain-object
// mapping over the already-fetched DashboardSnapshot.
import type { DashboardFluxCounts, DashboardTaskCard, KanbanBoardStatus } from '@/api/logistics'

// "Agenda zilei" filter tabs per the spec (§4.3) -- deliberately NOT the
// full KANBAN_STATUSES set: there's no 'Finalizat' tab (a finished task
// due today still shows under 'Toate', just not its own tab).
export const AGENDA_FILTER_TABS = ['Toate', 'De făcut', 'În lucru', 'Blocat'] as const
export type AgendaFilterTab = (typeof AGENDA_FILTER_TABS)[number]

/** Narrow the agenda list to one status tab -- 'Toate' is a pass-through. */
export function filterAgendaByStatus(
  agenda: DashboardTaskCard[],
  filter: AgendaFilterTab,
): DashboardTaskCard[] {
  if (filter === 'Toate') return agenda
  return agenda.filter((task) => task.status === filter)
}

// Fixed etapă order per the design spec §3 -- must stay in sync with the
// `etapa_parc` CHECK constraint in schema_logistics.py.
export const ETAPA_ORDER = ['În tranzit', 'În pregătire', 'În stoc', 'Expunere'] as const

export interface EtapaBreakdownRow {
  etapa: string
  count: number
  /** Share of the total vehicle count, 0-100 (rounded); 0 when the park is
   * empty so a bar never renders with a NaN width. */
  pct: number
}

/** `{etapa: count}` -> the ordered rows "Situația parcului" renders (bar +
 * legend). Every known etapă gets a row even at count 0 (so the breakdown
 * always shows all 4 stages, not just the ones currently populated);
 * defensive against an unexpected key the backend might return by
 * appending it after the known ones instead of silently dropping it. */
export function etapaBreakdownRows(
  situatiaParcului: Record<string, number> | undefined,
): EtapaBreakdownRow[] {
  const dict = situatiaParcului ?? {}
  const total = Object.values(dict).reduce((sum, n) => sum + n, 0)
  const pctOf = (count: number) => (total > 0 ? Math.round((count / total) * 100) : 0)

  const knownRows = ETAPA_ORDER.map((etapa) => {
    const count = dict[etapa] ?? 0
    return { etapa, count, pct: pctOf(count) }
  })

  const knownSet = new Set<string>(ETAPA_ORDER)
  const extraRows = Object.keys(dict)
    .filter((etapa) => !knownSet.has(etapa))
    .sort((a, b) => a.localeCompare(b))
    .map((etapa) => ({ etapa, count: dict[etapa], pct: pctOf(dict[etapa]) }))

  return [...knownRows, ...extraRows]
}

/** Today's date for the "Azi în parc" header, RO long form (e.g. "vineri,
 * 28 noiembrie 2026"). Takes an explicit `date` (defaulting to `new Date()`)
 * so the formatting itself stays testable without mocking the clock. */
export function formatTodayHeading(date: Date = new Date()): string {
  return date.toLocaleDateString('ro-RO', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  })
}

/** Badge color per Kanban status -- 'Blocat' reads as destructive (red)
 * everywhere else in the app (see Parc.tsx's Predare column), 'Finalizat'
 * as a quiet secondary, the two "active work" statuses as outline so they
 * don't visually compete with Blocat's urgency. */
export function statusBadgeVariant(
  status: KanbanBoardStatus,
): 'destructive' | 'secondary' | 'outline' {
  if (status === 'Blocat') return 'destructive'
  if (status === 'Finalizat') return 'secondary'
  return 'outline'
}

// ── Task 12: Flux-01 attention cards (second stat-card row) ────────────────

export interface FluxAttentionCard {
  key: keyof DashboardFluxCounts
  title: string
  value: number
}

/** The four Flux-01 attention counts as ordered stat-card configs. A missing
 *  `flux` (older snapshot / still loading) yields all-zero cards so the row
 *  renders without a crash. */
export function fluxAttentionCards(flux: DashboardFluxCounts | undefined): FluxAttentionCard[] {
  const f = flux ?? {
    livrari_2_zile_cu_blocaje: 0,
    preaviz_scurt: 0,
    reparatii_cmr_deschise: 0,
    receptii_in_clarificare: 0,
  }
  return [
    { key: 'livrari_2_zile_cu_blocaje', title: 'Livrări ≤2 zile cu blocaje', value: f.livrari_2_zile_cu_blocaje },
    { key: 'preaviz_scurt', title: 'Preaviz sub 2 zile', value: f.preaviz_scurt },
    { key: 'reparatii_cmr_deschise', title: 'Reparații CMR deschise', value: f.reparatii_cmr_deschise },
    { key: 'receptii_in_clarificare', title: 'Recepții în clarificare', value: f.receptii_in_clarificare },
  ]
}
