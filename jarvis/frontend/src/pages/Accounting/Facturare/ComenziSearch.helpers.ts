// Search-match predicate for the Comenzi Externe contracts list.
// Matches contract reference, client/supplier name, and — the point of this —
// the order numbers (nr_comanda) and VINs of the contract's anexa lines, so
// typing an order number or VIN surfaces its contract.

export interface SearchableContract {
  contract_ref: string
  supplier_name: string
  customer_name: string
  order_numbers?: string[]
  vins?: string[]
}

export function contractMatchesSearch(c: SearchableContract, query: string): boolean {
  const q = query.trim().toLowerCase()
  if (!q) return true
  return (
    c.contract_ref.toLowerCase().includes(q) ||
    c.customer_name.toLowerCase().includes(q) ||
    c.supplier_name.toLowerCase().includes(q) ||
    (c.order_numbers?.some(o => o.toLowerCase().includes(q)) ?? false) ||
    (c.vins?.some(v => v.toLowerCase().includes(q)) ?? false)
  )
}
