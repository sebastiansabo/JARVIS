// Pure mapping/validation/formatting logic for the Setări tab's 6
// sub-tabs, extracted out of Setari.tsx + its sub-tab components so it can
// be unit-tested without mounting React (Setari.helpers.test.ts). No side
// effects, no API imports -- just plain-object derivations over
// already-fetched rows/form state.
import type {
  CareProgram,
  ChecklistDestinatie,
  ChecklistItem,
  DispoRole,
  LogisticsPosition,
  MappingRuleMode,
} from '@/api/logistics'

// ── Sub-tab bar (?tab=setari&sub=...) ───────────────────────────────────

export type SetariSubTab =
  | 'reguli'
  | 'sincronizare'
  | 'statusuri'
  | 'locatii'
  | 'utilizatori'
  | 'checklisturi'
  | 'ingrijire'

export const SUB_PARAM = 'sub'
export const DEFAULT_SETARI_SUB_TAB: SetariSubTab = 'reguli'

export const SETARI_SUB_TAB_CONFIG: { value: SetariSubTab; label: string }[] = [
  { value: 'reguli', label: 'Reguli Dispo' },
  { value: 'sincronizare', label: 'Sincronizare' },
  { value: 'statusuri', label: 'Statusuri Dispo' },
  { value: 'locatii', label: 'Locații' },
  { value: 'utilizatori', label: 'Utilizatori' },
  { value: 'checklisturi', label: 'Checklisturi' },
  { value: 'ingrijire', label: 'Îngrijire' },
]

/** Narrows an arbitrary URL param value to a known sub-tab, or `null` when
 * it's missing/unrecognized (so the caller can fall back to the default
 * instead of rendering a blank/broken tab). */
export function isSetariSubTab(value: string | null): value is SetariSubTab {
  return value !== null && SETARI_SUB_TAB_CONFIG.some((t) => t.value === value)
}

// ── Reguli Dispo ─────────────────────────────────────────────────────────

/** Row subtitle: "trigger_code · mode · Rev N" -- the exact format the
 * prototype's rule rows show under the rule's name. */
export function formatRuleSummary(rule: { trigger_code: string; mode: MappingRuleMode; rev: number }): string {
  return `${rule.trigger_code} · ${rule.mode} · Rev ${rule.rev}`
}

/** A rule form is valid once it has a non-blank trigger_code -- the only
 * field the backend's create() actually requires (see
 * MappingRuleRepository.create). Mirrored here so the dialog's submit
 * button disables itself instead of round-tripping to learn that. */
export function isRuleFormValid(triggerCode: string): boolean {
  return triggerCode.trim().length > 0
}

export const RULE_MODES: readonly MappingRuleMode[] = ['Simulare', 'Activ']

// ── Locații ──────────────────────────────────────────────────────────────

/** "A-01, A-02, …" -- positions joined for display under a location row;
 * '—' when the location has none yet. */
export function formatPositionsSummary(positions: LogisticsPosition[]): string {
  if (positions.length === 0) return '—'
  return positions.map((p) => p.code).join(', ')
}

/** A location form is valid once both name and code are non-blank --
 * mirrors LocationRepository.create_location's own requirement. */
export function isLocationFormValid(name: string, code: string): boolean {
  return name.trim().length > 0 && code.trim().length > 0
}

/** A new position's code just needs to be non-blank. */
export function isPositionCodeValid(code: string): boolean {
  return code.trim().length > 0
}

// ── Checklisturi ─────────────────────────────────────────────────────────

// Fixed display order per the design spec's "Destinație" axis -- must stay
// in sync with checklists.py's `_VALID_DESTINATII`.
export const CHECKLIST_DESTINATIE_ORDER: readonly ChecklistDestinatie[] = [
  'Intern', 'AAP', 'Export', 'Expunere',
]

/** The 4 destinație checklists in the fixed display order above,
 * regardless of what order the backend returned them in. A destinatie the
 * backend hasn't returned yet (shouldn't happen once seeded, but defensive
 * against a partial response) is simply omitted rather than crashing. */
export function sortChecklistsByDestinatie<T extends { destinatie: ChecklistDestinatie }>(
  checklists: T[],
): T[] {
  const byDestinatie = new Map(checklists.map((c) => [c.destinatie, c]))
  return CHECKLIST_DESTINATIE_ORDER
    .map((d) => byDestinatie.get(d))
    .filter((c): c is T => c !== undefined)
}

/** "Inspecție PDI · Documente de livrare" -- items joined for display
 * under a destinatie row; a RO fallback when the list is empty. */
export function formatChecklistItemsSummary(items: ChecklistItem[]): string {
  if (items.length === 0) return 'Niciun pas definit.'
  return items.map((i) => i.label).join(' · ')
}

/** Immutable toggle of one item's `done` flag by index -- out-of-range
 * indices are a no-op (return the same array reference) rather than
 * throwing, since a stale index (e.g. a race with a concurrent edit)
 * shouldn't crash the editor. */
export function toggleChecklistItemDone(items: ChecklistItem[], index: number): ChecklistItem[] {
  if (index < 0 || index >= items.length) return items
  return items.map((item, i) => (i === index ? { ...item, done: !item.done } : item))
}

/** Immutable rename of one item's label by index. Same out-of-range
 * no-op behavior as toggleChecklistItemDone. */
export function renameChecklistItem(items: ChecklistItem[], index: number, label: string): ChecklistItem[] {
  if (index < 0 || index >= items.length) return items
  return items.map((item, i) => (i === index ? { ...item, label } : item))
}

/** Append a new, not-done item with the given (trimmed) label. A
 * blank/whitespace-only label is a no-op -- the editor's "Adaugă pas"
 * action shouldn't be able to insert an empty row. */
export function addChecklistItem(items: ChecklistItem[], label: string): ChecklistItem[] {
  const trimmed = label.trim()
  if (!trimmed) return items
  return [...items, { label: trimmed, done: false }]
}

/** Remove one item by index. Same out-of-range no-op behavior as
 * toggleChecklistItemDone. */
export function removeChecklistItem(items: ChecklistItem[], index: number): ChecklistItem[] {
  if (index < 0 || index >= items.length) return items
  return items.filter((_, i) => i !== index)
}

// ── Îngrijire (care programs) ────────────────────────────────────────────

/** "14 zile · V" -- the exact subtitle format the prototype's care-program
 * rows show. Either half may be unset (nullable columns) -- each falls
 * back to '—' independently rather than collapsing the whole string. */
export function formatCareProgramSummary(program: { interval_days: number | null; unit: string | null }): string {
  const interval = program.interval_days != null ? `${program.interval_days} zile` : '—'
  const unit = program.unit || '—'
  return `${interval} · ${unit}`
}

/** A care-program form is valid once name is non-blank -- mirrors
 * CareProgramRepository.create's own requirement. */
export function isCareProgramFormValid(name: string): boolean {
  return name.trim().length > 0
}

/** Badge variant for a care program's approval_state -- 'Așteaptă
 * aprobare' (the seed default) reads as a muted outline pending-state,
 * anything else (e.g. an approved/active program) as a quieter secondary
 * so it doesn't visually compete with a still-pending row. */
export function approvalStateBadgeVariant(state: CareProgram['approval_state']): 'outline' | 'secondary' {
  return state === 'Așteaptă aprobare' ? 'outline' : 'secondary'
}

// ── Statusuri Dispo (Task 5c, D1) ──────────────────────────────────────────

/** The four roles a Dispo status can play, in display order, with the RO
 * label + help text each picker shows. The `role` keys are the fixed
 * vocabulary (mirrored in dispo_status_repository.DISPO_ROLES); status values
 * themselves are data an admin maps. */
export const DISPO_ROLE_META: { role: DispoRole; label: string; description: string }[] = [
  {
    role: 'intrare_flux',
    label: 'Intrare în flux',
    description: 'Statusul Dispo care aduce o mașină în fluxul de pregătire (creează recepția).',
  },
  {
    role: 'stoc_curtici',
    label: 'Stoc Curtici',
    description: 'Statusul pentru mașinile încă în stocul Curtici — oglindite doar pentru căutarea după VIN la recepție.',
  },
  {
    role: 'livrat_dealer',
    label: 'Livrat dealer',
    description: 'Statusul raportat înapoi în Dispo când mașina este confirmată livrată la dealer.',
  },
  {
    role: 'livrat_client',
    label: 'Livrat client',
    description: 'Statusul raportat înapoi în Dispo când mașina este predată clientului (terminusul Predat).',
  },
]

/** Immutable toggle of a status in/out of a role's selected set, preserving
 * insertion order. Used by the Statusuri Dispo pickers before saving. */
export function toggleStatusSelection(selected: string[], status: string): string[] {
  return selected.includes(status) ? selected.filter((s) => s !== status) : [...selected, status]
}

// ── Sincronizare ─────────────────────────────────────────────────────────

/** "Ultima sincronizare" display value for the Conexiune Dispo card --
 * the most recent event's `received_at`, formatted as a RO date+time
 * string, or a RO "never happened yet" fallback when the journal is
 * empty. Assumes `events` is already newest-first (the backend's
 * `list_recent` orders that way) -- this only ever looks at index 0. */
export function formatLastSyncLabel(events: { received_at: string }[]): string {
  if (events.length === 0) return 'Niciodată'
  const parsed = new Date(events[0].received_at)
  if (Number.isNaN(parsed.getTime())) return 'Niciodată'
  return parsed.toLocaleString('ro-RO', {
    day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}
