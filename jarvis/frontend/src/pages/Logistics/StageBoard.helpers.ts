// Pure helpers for the Phase-2 stage board (StageBoard.tsx), extracted so the
// column normalization + chip/action derivations can be unit-tested without
// mounting React (StageBoard.helpers.test.ts). No side effects, no API calls —
// just derivations over the already-fetched GET /api/logistics/stages payload.
import type { StageChipTone, StageColumn, StageCard, StagesResponse, StageKey } from '@/api/logistics'

// The six columns left→right. Single source for the canonical order + RO
// labels; mirrors jarvis/logistics/services/stages.py STAGE_COLUMNS. The board
// renders from THIS list (not the response order) so a column is never missing
// or out of order even if the backend's payload drifts.
export const STAGE_ORDER: { key: StageKey; label: string }[] = [
  { key: 'in_tranzit', label: 'În tranzit' },
  { key: 'receptionat', label: 'Recepționat' },
  { key: 'dauna', label: 'Daună / Reparație' },
  { key: 'in_pregatire', label: 'În pregătire livrare' },
  { key: 'pregatit', label: 'Pregătit de predare' },
  { key: 'predat', label: 'Predat' },
]

/** The six columns in canonical order with canonical labels, each filled from
 * the response (missing → empty). Defensive against a partial/misordered/
 * drifted payload — the backend already groups, this just guarantees shape. */
export function toStageColumns(response: StagesResponse | undefined): StageColumn[] {
  const byKey = new Map((response?.columns ?? []).map((c) => [c.key, c]))
  return STAGE_ORDER.map(({ key, label }) => ({
    key,
    label,
    cars: byKey.get(key)?.cars ?? [],
  }))
}

/** Total cars across every column (the board's header count / empty check). */
export function totalCars(columns: StageColumn[]): number {
  return columns.reduce((sum, c) => sum + c.cars.length, 0)
}

/** Whether a card offers the "Marchează predat" action — only a car already
 * `Pregătit de predare` can be handed to the client (the backend enforces the
 * same precondition; this just gates the affordance). */
export function canMarkDelivered(card: StageCard): boolean {
  return card.stage === 'pregatit'
}

/** Chip tone → shadcn Badge variant. */
export function stageChipVariant(tone: StageChipTone): 'secondary' | 'outline' | 'destructive' {
  switch (tone) {
    case 'danger':
      return 'destructive'
    case 'warn':
      return 'outline'
    default:
      return 'secondary'
  }
}
