import { describe, it, expect } from 'vitest'
import {
  SETARI_SUB_TAB_CONFIG,
  isSetariSubTab,
  formatRuleSummary,
  isRuleFormValid,
  formatPositionsSummary,
  isLocationFormValid,
  isPositionCodeValid,
  CHECKLIST_DESTINATIE_ORDER,
  sortChecklistsByDestinatie,
  formatChecklistItemsSummary,
  toggleChecklistItemDone,
  renameChecklistItem,
  addChecklistItem,
  removeChecklistItem,
  formatCareProgramSummary,
  isCareProgramFormValid,
  approvalStateBadgeVariant,
  formatLastSyncLabel,
  DISPO_ROLE_META,
  toggleStatusSelection,
} from './Setari.helpers'
import type { ChecklistDestinatie, ChecklistItem, LogisticsPosition } from '@/api/logistics'

describe('isSetariSubTab', () => {
  it('accepts every configured sub-tab value', () => {
    for (const { value } of SETARI_SUB_TAB_CONFIG) {
      expect(isSetariSubTab(value)).toBe(true)
    }
  })

  it('rejects null and unknown strings', () => {
    expect(isSetariSubTab(null)).toBe(false)
    expect(isSetariSubTab('not-a-tab')).toBe(false)
    expect(isSetariSubTab('')).toBe(false)
  })
})

describe('formatRuleSummary', () => {
  it('joins trigger_code · mode · Rev N', () => {
    expect(formatRuleSummary({ trigger_code: 'Transport in derulare', mode: 'Simulare', rev: 1 }))
      .toBe('Transport in derulare · Simulare · Rev 1')
    expect(formatRuleSummary({ trigger_code: 'ETA actualizat', mode: 'Activ', rev: 3 }))
      .toBe('ETA actualizat · Activ · Rev 3')
  })
})

describe('isRuleFormValid', () => {
  it('requires a non-blank trigger_code', () => {
    expect(isRuleFormValid('Custom event')).toBe(true)
    expect(isRuleFormValid('  Custom event  ')).toBe(true)
    expect(isRuleFormValid('')).toBe(false)
    expect(isRuleFormValid('   ')).toBe(false)
  })
})

const position = (code: string, overrides: Partial<LogisticsPosition> = {}): LogisticsPosition => ({
  id: 1,
  location_id: 1,
  code,
  company_id: 990002,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  ...overrides,
})

describe('formatPositionsSummary', () => {
  it('joins position codes with ", "', () => {
    expect(formatPositionsSummary([position('A-01'), position('A-02'), position('Rampă 1')]))
      .toBe('A-01, A-02, Rampă 1')
  })

  it('falls back to "—" when there are no positions', () => {
    expect(formatPositionsSummary([])).toBe('—')
  })
})

describe('isLocationFormValid', () => {
  it('requires both name and code non-blank', () => {
    expect(isLocationFormValid('Depozit Nou', 'DEP-1')).toBe(true)
    expect(isLocationFormValid('', 'DEP-1')).toBe(false)
    expect(isLocationFormValid('Depozit Nou', '')).toBe(false)
    expect(isLocationFormValid('  ', '  ')).toBe(false)
  })
})

describe('isPositionCodeValid', () => {
  it('requires a non-blank code', () => {
    expect(isPositionCodeValid('A-01')).toBe(true)
    expect(isPositionCodeValid('')).toBe(false)
    expect(isPositionCodeValid('   ')).toBe(false)
  })
})

describe('CHECKLIST_DESTINATIE_ORDER / sortChecklistsByDestinatie', () => {
  const checklist = (destinatie: ChecklistDestinatie) => ({ destinatie, items: [] as ChecklistItem[] })

  it('is the fixed Intern/AAP/Export/Expunere order', () => {
    expect(CHECKLIST_DESTINATIE_ORDER).toEqual(['Intern', 'AAP', 'Export', 'Expunere'])
  })

  it('reorders an arbitrarily-ordered list into the fixed order', () => {
    const scrambled = [checklist('Expunere'), checklist('Intern'), checklist('Export'), checklist('AAP')]
    expect(sortChecklistsByDestinatie(scrambled).map((c) => c.destinatie))
      .toEqual(['Intern', 'AAP', 'Export', 'Expunere'])
  })

  it('omits a destinatie missing from the input rather than crashing', () => {
    const partial = [checklist('AAP'), checklist('Intern')]
    expect(sortChecklistsByDestinatie(partial).map((c) => c.destinatie)).toEqual(['Intern', 'AAP'])
  })
})

describe('formatChecklistItemsSummary', () => {
  it('joins item labels with " · "', () => {
    const items: ChecklistItem[] = [{ label: 'Inspecție PDI', done: false }, { label: 'Documente de livrare', done: true }]
    expect(formatChecklistItemsSummary(items)).toBe('Inspecție PDI · Documente de livrare')
  })

  it('falls back to a RO empty-state string when there are no items', () => {
    expect(formatChecklistItemsSummary([])).toBe('Niciun pas definit.')
  })
})

describe('toggleChecklistItemDone', () => {
  const items: ChecklistItem[] = [{ label: 'A', done: false }, { label: 'B', done: true }]

  it('flips only the targeted index, immutably', () => {
    const result = toggleChecklistItemDone(items, 0)
    expect(result).not.toBe(items)
    expect(result[0]).toEqual({ label: 'A', done: true })
    expect(result[1]).toEqual({ label: 'B', done: true })
    expect(items[0].done).toBe(false) // original array must be untouched
  })

  it('is a no-op for an out-of-range index', () => {
    expect(toggleChecklistItemDone(items, 5)).toBe(items)
    expect(toggleChecklistItemDone(items, -1)).toBe(items)
  })
})

describe('renameChecklistItem', () => {
  const items: ChecklistItem[] = [{ label: 'A', done: false }]

  it('renames only the targeted index, immutably', () => {
    const result = renameChecklistItem(items, 0, 'A renamed')
    expect(result).not.toBe(items)
    expect(result[0]).toEqual({ label: 'A renamed', done: false })
    expect(items[0].label).toBe('A')
  })

  it('is a no-op for an out-of-range index', () => {
    expect(renameChecklistItem(items, 9, 'x')).toBe(items)
  })
})

describe('addChecklistItem', () => {
  it('appends a trimmed, not-done item', () => {
    const result = addChecklistItem([], '  Pas nou  ')
    expect(result).toEqual([{ label: 'Pas nou', done: false }])
  })

  it('is a no-op for a blank/whitespace-only label', () => {
    expect(addChecklistItem([{ label: 'A', done: false }], '   ')).toEqual([{ label: 'A', done: false }])
  })
})

describe('removeChecklistItem', () => {
  const items: ChecklistItem[] = [{ label: 'A', done: false }, { label: 'B', done: false }]

  it('removes only the targeted index', () => {
    expect(removeChecklistItem(items, 0)).toEqual([{ label: 'B', done: false }])
  })

  it('is a no-op for an out-of-range index', () => {
    expect(removeChecklistItem(items, 9)).toBe(items)
  })
})

describe('formatCareProgramSummary', () => {
  it('joins "N zile · unit"', () => {
    expect(formatCareProgramSummary({ interval_days: 14, unit: 'V' })).toBe('14 zile · V')
    expect(formatCareProgramSummary({ interval_days: 7, unit: '%' })).toBe('7 zile · %')
  })

  it('falls back to "—" independently for either missing half', () => {
    expect(formatCareProgramSummary({ interval_days: null, unit: 'V' })).toBe('— · V')
    expect(formatCareProgramSummary({ interval_days: 14, unit: null })).toBe('14 zile · —')
    expect(formatCareProgramSummary({ interval_days: null, unit: null })).toBe('— · —')
    expect(formatCareProgramSummary({ interval_days: null, unit: '' })).toBe('— · —')
  })
})

describe('isCareProgramFormValid', () => {
  it('requires a non-blank name', () => {
    expect(isCareProgramFormValid('Spălare')).toBe(true)
    expect(isCareProgramFormValid('')).toBe(false)
    expect(isCareProgramFormValid('   ')).toBe(false)
  })
})

describe('approvalStateBadgeVariant', () => {
  it('maps the pending default to outline, everything else to secondary', () => {
    expect(approvalStateBadgeVariant('Așteaptă aprobare')).toBe('outline')
    expect(approvalStateBadgeVariant('Activ')).toBe('secondary')
    expect(approvalStateBadgeVariant('Aprobat')).toBe('secondary')
  })
})

describe('formatLastSyncLabel', () => {
  it('formats the newest (index 0) event\'s received_at as a RO date+time string', () => {
    const label = formatLastSyncLabel([{ received_at: '2026-11-28T09:30:00Z' }, { received_at: '2026-11-27T00:00:00Z' }])
    expect(label.toLowerCase()).toContain('noiembrie')
    expect(label).toContain('2026')
  })

  it('falls back to "Niciodată" when the journal is empty', () => {
    expect(formatLastSyncLabel([])).toBe('Niciodată')
  })

  it('falls back to "Niciodată" for an unparseable timestamp rather than "Invalid Date"', () => {
    expect(formatLastSyncLabel([{ received_at: 'not-a-date' }])).toBe('Niciodată')
  })
})

describe('Statusuri Dispo helpers', () => {
  it('lists the four roles in the fixed order', () => {
    expect(DISPO_ROLE_META.map((r) => r.role)).toEqual([
      'intrare_flux', 'stoc_curtici', 'livrat_dealer', 'livrat_client',
    ])
  })

  it('gives every role a non-empty RO label and description', () => {
    for (const { label, description } of DISPO_ROLE_META) {
      expect(label.length).toBeGreaterThan(0)
      expect(description.length).toBeGreaterThan(0)
    }
  })

  it('toggles a status in and out of the selection, preserving order', () => {
    expect(toggleStatusSelection([], 'A')).toEqual(['A'])
    expect(toggleStatusSelection(['A'], 'A')).toEqual([])
    expect(toggleStatusSelection(['A'], 'B')).toEqual(['A', 'B'])
    expect(toggleStatusSelection(['A', 'B'], 'A')).toEqual(['B'])
  })
})
