// Recurrence cadence helpers for the Activități tab.

export const cadencePreset: { label: string; days: number }[] = [
  { label: 'Săptămânal', days: 7 },
  { label: 'Lunar', days: 30 },
  { label: 'Trimestrial', days: 90 },
  { label: 'Anual', days: 365 },
]

/** Human label for a recurrence cadence; `null` = one-time. */
export function cadenceLabel(days: number | null): string {
  return days == null ? 'unic' : `la ${days} zile`
}
