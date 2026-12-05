import { describe, it, expect } from 'vitest'
import {
  AGENDA_FILTER_TABS,
  ETAPA_ORDER,
  filterAgendaByStatus,
  etapaBreakdownRows,
  formatTodayHeading,
  statusBadgeVariant,
  fluxAttentionCards,
} from './Azi.helpers'
import type { DashboardTaskCard } from '@/api/logistics'

const task = (overrides: Partial<DashboardTaskCard>): DashboardTaskCard => ({
  id: 1,
  title: 'Verificare la recepție',
  type: 'Recepție',
  status: 'De făcut',
  vehicle_model: 'Skoda Octavia',
  order_ref: 'AW-1001',
  location_name: null,
  position_code: null,
  assignee: 'Logistică',
  due_at: '2026-11-28T09:00:00Z',
  ...overrides,
})

describe('AGENDA_FILTER_TABS', () => {
  it('has Toate + the 3 non-Finalizat statuses, in that order', () => {
    expect(AGENDA_FILTER_TABS).toEqual(['Toate', 'De făcut', 'În lucru', 'Blocat'])
  })
})

describe('filterAgendaByStatus', () => {
  const agenda = [
    task({ id: 1, status: 'De făcut' }),
    task({ id: 2, status: 'În lucru' }),
    task({ id: 3, status: 'Blocat' }),
    task({ id: 4, status: 'Finalizat' }),
  ]

  it('passes every task through for "Toate", including Finalizat', () => {
    expect(filterAgendaByStatus(agenda, 'Toate').map((t) => t.id)).toEqual([1, 2, 3, 4])
  })

  it('narrows to an exact status match for any other tab', () => {
    expect(filterAgendaByStatus(agenda, 'Blocat').map((t) => t.id)).toEqual([3])
    expect(filterAgendaByStatus(agenda, 'În lucru').map((t) => t.id)).toEqual([2])
  })

  it('returns an empty list when nothing matches the tab', () => {
    expect(filterAgendaByStatus([task({ status: 'De făcut' })], 'Blocat')).toEqual([])
  })
})

describe('etapaBreakdownRows', () => {
  it('returns all 4 known etapas in fixed order, even when some are absent', () => {
    const rows = etapaBreakdownRows({ 'În stoc': 3, Expunere: 1 })
    expect(rows.map((r) => r.etapa)).toEqual(ETAPA_ORDER as unknown as string[])
    expect(rows.map((r) => r.count)).toEqual([0, 0, 3, 1])
  })

  it('computes each row\'s percentage of the total, rounded', () => {
    const rows = etapaBreakdownRows({ 'În tranzit': 1, 'În stoc': 3 })
    const total = rows.find((r) => r.etapa === 'În tranzit')
    const stoc = rows.find((r) => r.etapa === 'În stoc')
    expect(total?.pct).toBe(25)
    expect(stoc?.pct).toBe(75)
  })

  it('tolerates an undefined/empty dict as all-zero rows with 0% (no NaN)', () => {
    expect(etapaBreakdownRows(undefined).every((r) => r.count === 0 && r.pct === 0)).toBe(true)
    expect(etapaBreakdownRows({}).every((r) => r.count === 0 && r.pct === 0)).toBe(true)
  })

  it('appends an unexpected key instead of dropping it', () => {
    const rows = etapaBreakdownRows({ 'În stoc': 2, 'Etapă necunoscută': 1 })
    expect(rows.map((r) => r.etapa)).toEqual([...ETAPA_ORDER, 'Etapă necunoscută'])
    expect(rows.find((r) => r.etapa === 'Etapă necunoscută')?.count).toBe(1)
  })
})

describe('formatTodayHeading', () => {
  it('formats a date as a RO long-form weekday/day/month/year string', () => {
    const formatted = formatTodayHeading(new Date('2026-11-28T12:00:00Z'))
    expect(formatted.toLowerCase()).toContain('noiembrie')
    expect(formatted).toContain('2026')
  })
})

describe('statusBadgeVariant', () => {
  it('maps Blocat to destructive, Finalizat to secondary, everything else to outline', () => {
    expect(statusBadgeVariant('Blocat')).toBe('destructive')
    expect(statusBadgeVariant('Finalizat')).toBe('secondary')
    expect(statusBadgeVariant('De făcut')).toBe('outline')
    expect(statusBadgeVariant('În lucru')).toBe('outline')
  })
})

describe('fluxAttentionCards', () => {
  it('maps the four flux counts to ordered stat cards', () => {
    const cards = fluxAttentionCards({
      livrari_2_zile_cu_blocaje: 3,
      preaviz_scurt: 1,
      reparatii_cmr_deschise: 2,
      receptii_in_clarificare: 4,
    })
    expect(cards.map((c) => c.key)).toEqual([
      'livrari_2_zile_cu_blocaje', 'preaviz_scurt', 'reparatii_cmr_deschise', 'receptii_in_clarificare',
    ])
    expect(cards.map((c) => c.value)).toEqual([3, 1, 2, 4])
    expect(cards.every((c) => c.title.length > 0)).toBe(true)
  })

  it('renders all-zero cards when flux is missing (older snapshot / loading)', () => {
    const cards = fluxAttentionCards(undefined)
    expect(cards).toHaveLength(4)
    expect(cards.every((c) => c.value === 0)).toBe(true)
  })
})
