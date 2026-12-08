import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

vi.mock('@/api/buyback', () => ({
  buybackApi: {
    postOffer: vi.fn(() => Promise.resolve({ offer: {} })),
    recordDecision: vi.fn(() => Promise.resolve({ record: {} })),
    getLookupOptions: vi.fn(() => Promise.resolve({ vat_statuses: [], hold_reasons: [] })),
  },
}))

// role + permissions read at render → mutate per test to exercise gating.
const auth = vi.hoisted(() => ({ role: 'user', permissions: {} as Record<string, boolean> }))
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { role_name: auth.role, permissions: auth.permissions }, isLoading: false }),
}))

import BuybackOffersPanel from './BuybackOffersPanel'
import { buybackApi } from '@/api/buyback'
import type { BuybackRecord, BuybackOffer } from '@/types/buyback'

function renderPanel(
  status: string,
  perms: Record<string, boolean>,
  opts: { offers?: BuybackOffer[]; role?: string } = {}
) {
  auth.role = opts.role ?? 'user'
  auth.permissions = perms
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const record = { id: 5, status } as unknown as BuybackRecord
  return render(
    <QueryClientProvider client={qc}>
      <BuybackOffersPanel id={5} record={record} offers={opts.offers ?? []} />
    </QueryClientProvider>
  )
}

const pendingConsignmentOffer = [
  {
    id: 9,
    record_id: 5,
    offer_type: 'consignment',
    amount_eur: 45000,
    client_decision: 'pending',
    consignment_terms: {
      owner_price: 45000,
      currency: 'EUR',
      commission_type: 'percent',
      commission_value: 0,
      min_sale_price: null,
      contract_number: null,
      agreement_date: null,
      expiry_date: null,
    },
  },
] as unknown as BuybackOffer[]

const pendingInitialOffer = [
  {
    id: 3,
    record_id: 5,
    offer_type: 'initial',
    amount_eur: 9000,
    client_decision: 'pending',
  },
] as unknown as BuybackOffer[]

describe('BuybackOffersPanel consignment decision', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('CONSIGNMENT_OFFER + record.edit shows consignment accept/decline + annotated terms', () => {
    renderPanel('CONSIGNMENT_OFFER', { 'buyback.record.edit': true }, { offers: pendingConsignmentOffer })
    expect(screen.getByText(/Acceptă consignația/)).toBeInTheDocument()
    expect(screen.getByText(/Refuză consignația/)).toBeInTheDocument()
    expect(screen.getByText(/Termeni consignație propuși de agenție/)).toBeInTheDocument()
    expect(screen.getByText(/proprietarul primește prețul de mai jos/)).toBeInTheDocument()
    expect(screen.getByText(/Preț propus spre consignație: 45000 €/)).toBeInTheDocument()
    expect(screen.getByText(/Comision agenție: 0%/)).toBeInTheDocument()
  })

  it('CONSIGNMENT_OFFER without record.edit HIDES the decision buttons', () => {
    renderPanel('CONSIGNMENT_OFFER', {}, { offers: pendingConsignmentOffer })
    expect(screen.queryByText(/Acceptă consignația/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Refuză consignația/)).not.toBeInTheDocument()
  })

  it('accepting a consignment records the decision on the pending offer', async () => {
    renderPanel('CONSIGNMENT_OFFER', { 'buyback.record.edit': true }, { offers: pendingConsignmentOffer })
    fireEvent.click(screen.getByText(/Acceptă consignația/))
    await waitFor(() => expect(buybackApi.recordDecision).toHaveBeenCalled())
    expect(buybackApi.recordDecision).toHaveBeenCalledWith(5, 9, { decision: 'accepted' })
  })

  it('refusing a consignment records a declined decision', async () => {
    renderPanel('CONSIGNMENT_OFFER', { 'buyback.record.edit': true }, { offers: pendingConsignmentOffer })
    fireEvent.click(screen.getByText(/Refuză consignația/))
    fireEvent.click(screen.getByText('Confirmă refuzul'))
    await waitFor(() => expect(buybackApi.recordDecision).toHaveBeenCalled())
    expect(buybackApi.recordDecision).toHaveBeenCalledWith(
      5, 9, expect.objectContaining({ decision: 'declined' })
    )
  })

  it('a buy offer still shows the plain accept/decline labels (not the consignment ones)', () => {
    renderPanel('INITIAL_OFFER', { 'buyback.record.edit': true }, { offers: pendingInitialOffer })
    expect(screen.getByText(/Client a acceptat/)).toBeInTheDocument()
    expect(screen.getByText(/Client a refuzat/)).toBeInTheDocument()
    expect(screen.queryByText(/Acceptă consignația/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Termeni consignație/)).not.toBeInTheDocument()
  })
})
