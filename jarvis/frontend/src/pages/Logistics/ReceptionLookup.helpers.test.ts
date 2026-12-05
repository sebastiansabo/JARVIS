import { describe, it, expect } from 'vitest'

import {
  normalizeVin,
  isCompleteVin,
  receptionOutcome,
  canClarify,
} from './ReceptionLookup.helpers'

describe('normalizeVin', () => {
  it('uppercases and strips spaces/punctuation', () => {
    expect(normalizeVin('  wauzzz f27 rn012345 ')).toBe('WAUZZZF27RN012345')
    expect(normalizeVin('wvwzzz-1kz-aw000001')).toBe('WVWZZZ1KZAW000001')
  })
})

describe('isCompleteVin', () => {
  it('is true only at a full 17-char VIN', () => {
    expect(isCompleteVin('WAUZZZF27RN012345')).toBe(true) // 17
    expect(isCompleteVin('WAUZZZF27RN01234')).toBe(false) // 16
    expect(isCompleteVin('wauzzz f27 rn012345')).toBe(true) // normalized → 17
    expect(isCompleteVin('')).toBe(false)
  })
})

describe('receptionOutcome', () => {
  it('gives a plainly-worded label + action for each of the four matches', () => {
    expect(receptionOutcome('tranzit').label).toMatch(/tranzit/i)
    expect(receptionOutcome('parc').label).toMatch(/recep[țt]ionat/i)
    expect(receptionOutcome('curtici').label).toMatch(/curtici/i)
    expect(receptionOutcome('none').label).toMatch(/necunoscut|nu/i)
  })

  it('tones the "open reception" outcome as actionable and parc as neutral', () => {
    expect(receptionOutcome('tranzit').tone).toBe('ready')
    expect(receptionOutcome('parc').tone).toBe('done')
    expect(receptionOutcome('none').tone).toBe('warn')
  })
})

describe('canClarify', () => {
  it('offers "recepționează în clarificare" only when the VIN is not a known transit/parc car', () => {
    expect(canClarify('none')).toBe(true)
    expect(canClarify('curtici')).toBe(true)
    expect(canClarify('tranzit')).toBe(false)
    expect(canClarify('parc')).toBe(false)
  })
})
