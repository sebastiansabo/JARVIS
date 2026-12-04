import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

const { getDispoStatuses, setDispoStatusMap } = vi.hoisted(() => ({
  getDispoStatuses: vi.fn(), setDispoStatusMap: vi.fn(),
}))
vi.mock('@/api/logistics', async (orig) => {
  const actual = await orig<typeof import('@/api/logistics')>()
  return { ...actual, logisticsApi: { getDispoStatuses, setDispoStatusMap } }
})

import { SetariStatusuriDispo } from './SetariStatusuriDispo'

function wrap() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}><SetariStatusuriDispo /></QueryClientProvider>,
  )
}

beforeEach(() => {
  getDispoStatuses.mockReset()
  setDispoStatusMap.mockReset()
})

describe('SetariStatusuriDispo', () => {
  it('renders a picker for each of the four roles fed by the catalog', async () => {
    getDispoStatuses.mockResolvedValue({
      catalog: ['În tranzit către dealer', 'Intrare Curtici', 'Livrat dealer'],
      status_map: { intrare_flux: [], stoc_curtici: [], livrat_dealer: [], livrat_client: [] },
      missing_in_dispo: [],
    })
    wrap()
    expect(await screen.findByText('Intrare în flux')).toBeInTheDocument()
    expect(screen.getByText('Stoc Curtici')).toBeInTheDocument()
    expect(screen.getByText('Livrat client')).toBeInTheDocument()
    // 'Livrat dealer' is both a role label and a catalog status here.
    expect(screen.getAllByText('Livrat dealer').length).toBeGreaterThan(0)
    // each catalog status appears as a selectable option (one checkbox label
    // per status, per role => 4 roles * 1 occurrence of this status each)
    expect(screen.getAllByText('În tranzit către dealer').length).toBe(4)
  })

  it('shows the "catalog not received yet" note when the catalog is empty', async () => {
    getDispoStatuses.mockResolvedValue({
      catalog: [],
      status_map: { intrare_flux: [], stoc_curtici: [], livrat_dealer: [], livrat_client: [] },
      missing_in_dispo: [],
    })
    wrap()
    expect(await screen.findByText(/nu a fost încă primit de la Dispo/i)).toBeInTheDocument()
  })

  it('warns about mapped statuses missing from the catalog', async () => {
    getDispoStatuses.mockResolvedValue({
      catalog: ['Altceva'],
      status_map: { intrare_flux: ['Vechi'], stoc_curtici: [], livrat_dealer: [], livrat_client: [] },
      missing_in_dispo: ['Vechi'],
    })
    wrap()
    expect(await screen.findByText(/nu mai apar în catalogul Dispo/i)).toBeInTheDocument()
  })

  it('saves a role mapping when a status is checked', async () => {
    getDispoStatuses.mockResolvedValue({
      catalog: ['În tranzit către dealer'],
      status_map: { intrare_flux: [], stoc_curtici: [], livrat_dealer: [], livrat_client: [] },
      missing_in_dispo: [],
    })
    setDispoStatusMap.mockResolvedValue({
      catalog: ['În tranzit către dealer'],
      status_map: { intrare_flux: ['În tranzit către dealer'], stoc_curtici: [], livrat_dealer: [], livrat_client: [] },
      missing_in_dispo: [],
    })
    wrap()
    await screen.findByText('Intrare în flux')
    // first role card's checkbox for the single catalog status
    const checkboxes = screen.getAllByRole('checkbox')
    fireEvent.click(checkboxes[0])
    fireEvent.click(screen.getAllByRole('button', { name: /Salvează/i })[0])
    await waitFor(() => expect(setDispoStatusMap).toHaveBeenCalledWith('intrare_flux', ['În tranzit către dealer']))
  })
})
