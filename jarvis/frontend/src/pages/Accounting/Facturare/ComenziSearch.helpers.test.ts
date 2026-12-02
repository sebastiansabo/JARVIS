import { describe, it, expect } from 'vitest'
import { contractMatchesSearch } from './ComenziSearch.helpers'

const base = {
  contract_ref: 'CTR-100',
  supplier_name: 'Porsche Romania',
  customer_name: 'Acme SRL',
  order_numbers: ['152763', '152773'],
  vins: ['WAUZZZFJ9VA000952'],
}

describe('contractMatchesSearch', () => {
  it('matches by order number (the fix)', () => {
    expect(contractMatchesSearch(base, '152763')).toBe(true)
    expect(contractMatchesSearch(base, '999999')).toBe(false)
  })

  it('matches by VIN, case-insensitive', () => {
    expect(contractMatchesSearch(base, 'wauzzzfj9va000952')).toBe(true)
  })

  it('still matches contract_ref / client / supplier', () => {
    expect(contractMatchesSearch(base, 'ctr-100')).toBe(true)
    expect(contractMatchesSearch(base, 'acme')).toBe(true)
    expect(contractMatchesSearch(base, 'porsche')).toBe(true)
  })

  it('empty query matches everything; missing arrays are safe', () => {
    expect(contractMatchesSearch(base, '   ')).toBe(true)
    expect(contractMatchesSearch({ contract_ref: 'X', supplier_name: 'S', customer_name: 'C' }, '152763')).toBe(false)
  })
})
