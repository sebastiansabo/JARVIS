import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'

const { getCalendar, listVehicles, createTask } = vi.hoisted(() => ({
  getCalendar: vi.fn(), listVehicles: vi.fn(), createTask: vi.fn(),
}))
vi.mock('@/api/logistics', () => ({ logisticsApi: { getCalendar, listVehicles, createTask } }))

import { ParcCalendar } from './Calendar'

const pad = (n: number) => String(n).padStart(2, '0')
const now = new Date()
const todayKey = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`

function wrap() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}><MemoryRouter><ParcCalendar /></MemoryRouter></QueryClientProvider>,
  )
}

beforeEach(() => {
  localStorage.clear()
  getCalendar.mockReset()
  listVehicles.mockReset()
  getCalendar.mockResolvedValue({
    appointments: [{
      id: 1, title: 'Recepție AW-1', type: 'Recepție', vehicle_model: 'Audi A4',
      order_ref: 'AW-1', day: todayKey, time: `${todayKey}T09:30:00`, resource: 'Logistică',
    }],
  })
  listVehicles.mockResolvedValue({ vehicles: [] })
})

describe('ParcCalendar views', () => {
  it('shows the appointment in the default week grid', async () => {
    wrap()
    expect(await screen.findByText('Recepție AW-1')).toBeInTheDocument()
  })

  it('switches to Lună (month grid) and still shows the appointment', async () => {
    wrap()
    await screen.findByText('Recepție AW-1')
    fireEvent.click(screen.getByRole('button', { name: 'Lună' }))
    expect((await screen.findAllByText('Recepție AW-1')).length).toBeGreaterThan(0)
  })

  it('switches to Zi (single day) and still shows the appointment', async () => {
    wrap()
    await screen.findByText('Recepție AW-1')
    fireEvent.click(screen.getByRole('button', { name: 'Zi' }))
    expect((await screen.findAllByText('Recepție AW-1')).length).toBeGreaterThan(0)
  })
})
