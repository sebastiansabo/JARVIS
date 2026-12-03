import { describe, it, expect } from 'vitest'
import { historyEventLabel, formatHistoryDiff } from './VehicleDetail.helpers'

describe('historyEventLabel', () => {
  it('maps each of the 7 logistics history event types to a Romanian label', () => {
    expect(historyEventLabel('created')).toBe('Creat')
    expect(historyEventLabel('eta_updated')).toBe('ETA actualizat')
    expect(historyEventLabel('eta_no_open_task')).toBe('ETA (fără task)')
    expect(historyEventLabel('intake_backfill')).toBe('Completare intake')
    expect(historyEventLabel('task_moved')).toBe('Task mutat')
    expect(historyEventLabel('reception_confirmed')).toBe('Recepție confirmată')
    expect(historyEventLabel('care_measured')).toBe('Îngrijire măsurată')
  })

  it('passes an unknown event type through unchanged', () => {
    expect(historyEventLabel('some_future_event')).toBe('some_future_event')
  })
})

describe('formatHistoryDiff', () => {
  it('renders a compact old → new string', () => {
    expect(formatHistoryDiff('În tranzit', 'În stoc')).toBe('În tranzit → În stoc')
  })

  it('shows only the new value when there is no old value', () => {
    expect(formatHistoryDiff(null, 'În stoc')).toBe('În stoc')
  })

  it('does not throw on null/empty inputs', () => {
    expect(formatHistoryDiff(null, null)).toBe('')
    expect(formatHistoryDiff(undefined, undefined)).toBe('')
  })

  it('stringifies object diffs instead of printing [object Object]', () => {
    expect(formatHistoryDiff(null, { bay: 'A-02' })).toContain('A-02')
  })
})
