import { describe, it, expect } from 'vitest'

import { parseAccessoriesInput, isDeliveryDateValid } from './LivrareTab.helpers'

describe('parseAccessoriesInput', () => {
  it('splits on commas/newlines, trims, and drops empties', () => {
    expect(parseAccessoriesInput('Covorașe, Set roți iarnă\nCârlig remorcare')).toEqual([
      'Covorașe', 'Set roți iarnă', 'Cârlig remorcare',
    ])
    expect(parseAccessoriesInput('  ,  ,')).toEqual([])
    expect(parseAccessoriesInput('')).toEqual([])
  })
})

describe('isDeliveryDateValid', () => {
  it('accepts a YYYY-MM-DD date and rejects blank/garbage', () => {
    expect(isDeliveryDateValid('2026-12-20')).toBe(true)
    expect(isDeliveryDateValid('')).toBe(false)
    expect(isDeliveryDateValid('not-a-date')).toBe(false)
  })
})
