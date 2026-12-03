// Pure render helpers for the Fișa mașinii Istoric (timeline) tab, extracted
// so the event-label map and diff formatting are unit-testable without the DOM.
//
// The backend stores 7 technical history event_types with raw old/new JSONB
// diffs (see jarvis/logistics/services/rules.py + moves.py); these turn them
// into Romanian labels + a compact "old → new" string for display.

const EVENT_LABELS: Record<string, string> = {
  created: 'Creat',
  eta_updated: 'ETA actualizat',
  eta_no_open_task: 'ETA (fără task)',
  intake_backfill: 'Completare intake',
  task_moved: 'Task mutat',
  reception_confirmed: 'Recepție confirmată',
  care_measured: 'Îngrijire măsurată',
}

/** Romanian label for a history event_type; unknown types pass through. */
export function historyEventLabel(eventType: string): string {
  return EVENT_LABELS[eventType] ?? eventType
}

/** Readable rendering of a single old/new JSONB value — objects become
 * `key: value` pairs, arrays comma-joined, primitives stringified, null → ''. */
function formatValue(value: unknown): string {
  if (value == null) return ''
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return String(value)
  }
  if (Array.isArray(value)) {
    return value.map(formatValue).filter(Boolean).join(', ')
  }
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => `${k}: ${formatValue(v)}`)
      .join(', ')
  }
  return String(value)
}

/** Compact "old → new" diff; only the side that has a value when one is empty,
 * '' when both are. Never prints "[object Object]". */
export function formatHistoryDiff(oldValue: unknown, newValue: unknown): string {
  const oldStr = formatValue(oldValue)
  const newStr = formatValue(newValue)
  if (!oldStr && !newStr) return ''
  if (!oldStr) return newStr
  if (!newStr) return oldStr
  return `${oldStr} → ${newStr}`
}
