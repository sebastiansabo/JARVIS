import { describe, it, expect } from 'vitest'
import { cadenceLabel, cadencePreset } from './ActivitatiTab.helpers'

describe('cadenceLabel', () => {
  it('maps days to a Romanian cadence, null to one-time', () => {
    expect(cadenceLabel(30)).toBe('la 30 zile')
    expect(cadenceLabel(7)).toBe('la 7 zile')
    expect(cadenceLabel(null)).toBe('unic')
  })
})

describe('cadencePreset', () => {
  it('offers Săptămânal/Lunar/Trimestrial/Anual day counts', () => {
    expect(cadencePreset.find((p) => p.days === 30)?.label).toBe('Lunar')
    expect(cadencePreset.find((p) => p.days === 7)?.label).toBe('Săptămânal')
    expect(cadencePreset.map((p) => p.days)).toEqual([7, 30, 90, 365])
  })
})
