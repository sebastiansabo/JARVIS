import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { VehicleDetail as VehicleDetailData } from '@/api/logistics'

const { getVehicleDetail, createCareTask, addCost, deleteCost, uploadDocument, deleteDocument, uploadPhoto, deletePhoto, addDamage, deleteDamage } = vi.hoisted(() => ({
  getVehicleDetail: vi.fn(), createCareTask: vi.fn(), addCost: vi.fn(),
  deleteCost: vi.fn(), uploadDocument: vi.fn(), deleteDocument: vi.fn(),
  uploadPhoto: vi.fn(), deletePhoto: vi.fn(), addDamage: vi.fn(), deleteDamage: vi.fn(),
}))
vi.mock('@/api/logistics', () => ({
  logisticsApi: { getVehicleDetail, createCareTask, addCost, deleteCost, uploadDocument, deleteDocument, uploadPhoto, deletePhoto, addDamage, deleteDamage },
}))

import VehicleDetail from './VehicleDetail'

function detailFixture(overrides: Partial<VehicleDetailData> = {}): VehicleDetailData {
  return {
    vehicle: {
      id: 5, order_ref: 'AW-2418', vin: null, model: 'Audi Q5', plate: null,
      destinatie: 'Intern', etapa_parc: 'În tranzit', predare: 'În așteptare',
      eta: '2026-11-27T09:30:00', arrived_at: null, location_id: 1, position_id: null,
      location_name: 'Calea Turzii', position_code: null, company_id: 11,
      confirmed_fields: {}, updated_at: '2026-11-27T07:50:00',
    },
    history: [{ id: 1, event_type: 'created', old_value: null, new_value: null, actor: 'intake:jarvis-alpha', created_at: '2026-11-27T07:50:00' }],
    tasks: [{ id: 1, action: 'Recepționează mașina', type: 'Recepție', status: 'În lucru', assignee: 'Logistică', due_at: null }],
    care: [],
    checklist: { destinatie: 'Intern', items: ['Inspecție PDI'] },
    carpark: { matched: false, vin: null, costs: [], documents: [] },
    logistics_costs: [{ id: 10, cost_type: 'transport', description: null, amount: 1500, currency: 'EUR', incurred_on: null, created_at: '2026-11-27T08:00:00' }],
    logistics_documents: [{ id: 20, document_type: 'talon', title: 'Talon', file_url: 'https://drive.example/talon', mime_type: 'application/pdf', expires_on: null, created_at: '2026-11-27T08:00:00' }],
    logistics_photos: [],
    logistics_damages: [],
    can_write: true,
    ...overrides,
  }
}

function renderDetail() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={['/app/service/parc/5']}>
        <Routes><Route path="/app/service/parc/:id" element={<VehicleDetail />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  for (const fn of [getVehicleDetail, createCareTask, addCost, deleteCost, uploadDocument, deleteDocument]) fn.mockReset()
  createCareTask.mockResolvedValue({})
  addCost.mockResolvedValue({ cost: {} })
})

describe('VehicleDetail v2 (Fișa mașinii)', () => {
  it('shows the identity header + Etapă Parc status card', async () => {
    getVehicleDetail.mockResolvedValue(detailFixture())
    renderDetail()
    expect(await screen.findByText('Audi Q5')).toBeInTheDocument()
    expect(screen.getByText('În tranzit')).toBeInTheDocument()
  })

  it('shows the logistics cost + document on the Sinteză overview', async () => {
    getVehicleDetail.mockResolvedValue(detailFixture())
    renderDetail()
    await screen.findByText('Audi Q5')
    expect(screen.getByText(/1500/)).toBeInTheDocument()
    const link = screen.getByRole('link', { name: /Talon/ })
    expect(link).toHaveAttribute('href', 'https://drive.example/talon')
  })

  it('shows add affordances when can_write, and calls addCost on submit', async () => {
    getVehicleDetail.mockResolvedValue(detailFixture())
    renderDetail()
    await screen.findByText('Audi Q5')
    fireEvent.click(screen.getByRole('button', { name: /Adaugă cost/ }))
    fireEvent.change(await screen.findByLabelText(/Tip cost/), { target: { value: 'transport' } })
    fireEvent.change(screen.getByLabelText(/Sumă/), { target: { value: '250' } })
    fireEvent.click(screen.getByRole('button', { name: /^Adaugă$/ }))
    await waitFor(() => expect(addCost).toHaveBeenCalledWith(5, expect.objectContaining({ cost_type: 'transport', amount: 250 })))
  })

  it('never renders a non-http(s) document URL as a clickable link (XSS guard)', async () => {
    getVehicleDetail.mockResolvedValue(detailFixture({
      logistics_documents: [{ id: 20, document_type: 'talon', title: 'Evil', file_url: 'javascript:alert(1)', mime_type: null, created_at: '2026-11-27T08:00:00' }],
    }))
    renderDetail()
    await screen.findByText('Audi Q5')
    expect(screen.getByText('Evil')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Evil/ })).not.toBeInTheDocument()
  })

  it('badges an expired document and the upload dialog has an expiry date field', async () => {
    getVehicleDetail.mockResolvedValue(detailFixture({
      logistics_documents: [{ id: 20, document_type: 'itp', title: 'ITP', file_url: 'https://x', mime_type: null, expires_on: '2020-01-01', created_at: '2026-11-27T08:00:00' }],
    }))
    renderDetail()
    await screen.findByText('Audi Q5')
    expect(screen.getByText(/expirat/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Încarcă document/ }))
    expect(await screen.findByLabelText(/Expir[ăa] la/)).toBeInTheDocument()
  })

  it('shows the Poze & Daune tab with a photo, a damage, and the add affordances', async () => {
    getVehicleDetail.mockResolvedValue(detailFixture({
      logistics_photos: [{ id: 1, url: 'https://cdn.example/fata.jpg', caption: 'Față', created_at: '2026-11-27T08:00:00' }],
      logistics_damages: [{ id: 1, zone: 'Bara față', description: null, severity: 'ușoară', photo_url: null, created_at: '2026-11-27T08:00:00' }],
    }))
    renderDetail()
    await screen.findByText('Audi Q5')
    fireEvent.mouseDown(screen.getByRole('tab', { name: /Poze & Daune/ }))
    const img = await screen.findByRole('img')
    expect(img).toHaveAttribute('src', 'https://cdn.example/fata.jpg')
    expect(screen.getByText('Bara față')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Adaugă poz/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Adaugă daun/ })).toBeInTheDocument()
  })

  it('hides add affordances when not can_write', async () => {
    getVehicleDetail.mockResolvedValue(detailFixture({ can_write: false }))
    renderDetail()
    await screen.findByText('Audi Q5')
    expect(screen.queryByRole('button', { name: /Adaugă cost/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Încarcă document/ })).not.toBeInTheDocument()
  })
})
