import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { VehicleDetail as VehicleDetailData } from '@/api/logistics'

const { getVehicleDetail } = vi.hoisted(() => ({ getVehicleDetail: vi.fn() }))
vi.mock('@/api/logistics', () => ({ logisticsApi: { getVehicleDetail } }))

import VehicleDetail from './VehicleDetail'

function detailFixture(overrides: Partial<VehicleDetailData> = {}): VehicleDetailData {
  return {
    vehicle: {
      id: 5, order_ref: 'AW-1203', vin: 'WAUZZZ8V1FA000001', model: 'Audi A4',
      plate: 'B-123-ABC', destinatie: 'AAP', etapa_parc: 'Expunere',
      predare: 'Pregătit de predare', eta: null, arrived_at: '2026-11-28T10:00:00',
      location_id: 1, position_id: 2, location_name: 'Calea Turzii',
      position_code: 'A-02', company_id: 11,
    },
    history: [{
      id: 1, event_type: 'reception_confirmed', old_value: null,
      new_value: { bay: 'A-02' }, actor: 'intake:jarvis-alpha',
      created_at: '2026-11-28T09:00:00',
    }],
    tasks: [{ id: 1, action: 'Recepție programată', type: 'Recepție', status: 'De făcut', assignee: 'Logistică', due_at: null }],
    care: [{ id: 2, action: 'Verificare baterie 12V', type: 'Îngrijire', status: 'În lucru', assignee: 'Service', due_at: null }],
    checklist: { destinatie: 'AAP', items: ['Inspecție PDI', 'Documente de livrare'] },
    carpark: {
      matched: true, vin: 'WAUZZZ8V1FA000001', carpark_vehicle_id: 9,
      costs: [{ id: 1, cost_type: 'transport', description: null, currency: 'EUR', planned_amount: 1500 }],
      documents: [{ id: 1, document_type: 'talon', title: 'Talon', file_url: 'https://drive.example/talon', mime_type: 'application/pdf' }],
    },
    ...overrides,
  }
}

function renderDetail() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/app/service/parc/5']}>
        <Routes>
          <Route path="/app/service/parc/:id" element={<VehicleDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => getVehicleDetail.mockReset())

describe('VehicleDetail (Fișa mașinii)', () => {
  it('shows identity, the Istoric timeline, and links Documente to the presigned file', async () => {
    getVehicleDetail.mockResolvedValue(detailFixture())
    renderDetail()

    // identity header
    expect(await screen.findByText('Audi A4')).toBeInTheDocument()
    expect(screen.getByText(/B-123-ABC/)).toBeInTheDocument()
    // Istoric tab (default) renders the Romanian event label, not the raw type
    expect(screen.getByText('Recepție confirmată')).toBeInTheDocument()

    // switch to Documente -> the doc is a link to its file_url
    fireEvent.mouseDown(screen.getByRole('tab', { name: /Documente/ }))
    const link = await screen.findByRole('link', { name: /Talon/ })
    expect(link).toHaveAttribute('href', 'https://drive.example/talon')
  })

  it('shows an empty state in Costuri when the car has no CarPark match', async () => {
    getVehicleDetail.mockResolvedValue(detailFixture({
      carpark: { matched: false, vin: null, costs: [], documents: [] },
    }))
    renderDetail()

    expect(await screen.findByText('Audi A4')).toBeInTheDocument()
    fireEvent.mouseDown(screen.getByRole('tab', { name: /Costuri/ }))
    expect(await screen.findByText(/VIN neconfirmat|Fără date CarPark/)).toBeInTheDocument()
  })
})
