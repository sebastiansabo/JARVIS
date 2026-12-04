import { describe, it, expect } from 'vitest'

import type { StagesResponse, StageCard } from '@/api/logistics'
import {
  STAGE_ORDER,
  toStageColumns,
  totalCars,
  canMarkDelivered,
  stageChipVariant,
} from './StageBoard.helpers'

function card(id: number, stage: StageCard['stage']): StageCard {
  return { id, model: 'A4', order_ref: `AW-${id}`, vin: null, stage, owner: null, chips: [] }
}

describe('STAGE_ORDER', () => {
  it('is the six process stages left→right', () => {
    expect(STAGE_ORDER.map((c) => c.key)).toEqual([
      'in_tranzit', 'receptionat', 'dauna', 'in_pregatire', 'pregatit', 'predat',
    ])
  })
})

describe('toStageColumns', () => {
  it('always returns all six columns in canonical order, even when the response omits some', () => {
    const resp: StagesResponse = {
      columns: [{ key: 'dauna', label: 'Daună / Reparație', cars: [card(1, 'dauna')] }],
    }
    const cols = toStageColumns(resp)
    expect(cols.map((c) => c.key)).toEqual([
      'in_tranzit', 'receptionat', 'dauna', 'in_pregatire', 'pregatit', 'predat',
    ])
    expect(cols.find((c) => c.key === 'dauna')!.cars).toHaveLength(1)
    expect(cols.find((c) => c.key === 'in_tranzit')!.cars).toEqual([])
  })

  it('falls back to empty columns for an undefined response', () => {
    const cols = toStageColumns(undefined)
    expect(cols).toHaveLength(6)
    expect(totalCars(cols)).toBe(0)
  })

  it('uses canonical labels even if the backend label drifts', () => {
    const resp: StagesResponse = { columns: [{ key: 'predat', label: 'wrong', cars: [] }] }
    expect(toStageColumns(resp).find((c) => c.key === 'predat')!.label).toBe('Predat')
  })
})

describe('totalCars', () => {
  it('sums the cars across every column', () => {
    const cols = toStageColumns({
      columns: [
        { key: 'in_tranzit', label: 'În tranzit', cars: [card(1, 'in_tranzit'), card(2, 'in_tranzit')] },
        { key: 'predat', label: 'Predat', cars: [card(3, 'predat')] },
      ],
    })
    expect(totalCars(cols)).toBe(3)
  })
})

describe('canMarkDelivered', () => {
  it('is true only for a card in the Pregătit column', () => {
    expect(canMarkDelivered(card(1, 'pregatit'))).toBe(true)
    expect(canMarkDelivered(card(2, 'in_pregatire'))).toBe(false)
    expect(canMarkDelivered(card(3, 'predat'))).toBe(false)
  })
})

describe('stageChipVariant', () => {
  it('maps tone → a shadcn Badge variant', () => {
    expect(stageChipVariant('danger')).toBe('destructive')
    expect(stageChipVariant('warn')).toBe('outline')
    expect(stageChipVariant('neutral')).toBe('secondary')
  })
})
