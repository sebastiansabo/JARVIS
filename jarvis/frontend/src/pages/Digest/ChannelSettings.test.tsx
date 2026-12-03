import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { vi, describe, it, expect, beforeEach } from 'vitest'
import ChannelSettings from './ChannelSettings'
import { digestApi } from '@/api/digest'
import type { DigestChannel } from '@/types/digest'

vi.mock('@/api/digest', () => ({
  digestApi: {
    getMembers: vi.fn(() => Promise.resolve({ success: true, data: [] })),
    searchUsers: vi.fn(() => Promise.resolve({ success: true, data: [] })),
    updateChannelSettings: vi.fn(() => Promise.resolve({ success: true, data: {} })),
  },
}))

const mk = (o: Partial<DigestChannel> = {}): DigestChannel => ({
  id: 1, name: 'Grup', description: '', type: 'general', is_private: false,
  allow_member_posts: true, allow_reactions: true, allow_images: true,
  auto_delete_days: null, notify_mode: 'all', created_by: 1, created_by_name: '',
  member_count: 2, post_count: 0, unread_count: 0, avatar_url: null,
  pinned_at: null, archived_at: null, muted: false,
  last_message_content: null, last_message_type: null, last_message_at: null, last_message_author: null,
  is_direct: false, counterpart_user_id: null, counterpart_name: null,
  created_at: '', updated_at: '',
  forced_channels: [],
  ...o,
})

function renderSettings(channel: DigestChannel) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <ChannelSettings channel={channel} onBack={() => {}} />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('ChannelSettings — Livrare forțată', () => {
  it('renders four forced-delivery toggles and persists a change', async () => {
    renderSettings(mk({ id: 1, forced_channels: [] }))

    const emailSwitch = await screen.findByRole('switch', { name: 'Email' })
    expect(screen.getByRole('switch', { name: 'În app' })).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Push' })).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'SMS' })).toBeInTheDocument()

    fireEvent.click(emailSwitch)

    await waitFor(() =>
      expect(digestApi.updateChannelSettings).toHaveBeenCalledWith(1, { forced_channels: ['email'] }),
    )
  })

  it('removing one surface keeps the others (filter does not drop unrelated entries)', async () => {
    renderSettings(mk({ id: 1, forced_channels: ['push', 'email'] }))

    const emailSwitch = await screen.findByRole('switch', { name: 'Email' })
    fireEvent.click(emailSwitch)

    await waitFor(() =>
      expect(digestApi.updateChannelSettings).toHaveBeenCalledWith(1, { forced_channels: ['push'] }),
    )
  })

  it('reflects existing forced_channels as checked', async () => {
    renderSettings(mk({ forced_channels: ['push', 'email'] }))

    expect(await screen.findByRole('switch', { name: 'Push' })).toHaveAttribute('data-state', 'checked')
    expect(screen.getByRole('switch', { name: 'Email' })).toHaveAttribute('data-state', 'checked')
    expect(screen.getByRole('switch', { name: 'În app' })).toHaveAttribute('data-state', 'unchecked')
    expect(screen.getByRole('switch', { name: 'SMS' })).toHaveAttribute('data-state', 'unchecked')
  })
})
