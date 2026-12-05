// Pure helpers for the Livrare tab's delivery-request form (Task 11 / D7),
// unit-tested without React (LivrareTab.helpers.test.ts).

/** Split a free-text accessories box into a clean list — one per line or
 *  comma-separated, trimmed, empties dropped. */
export function parseAccessoriesInput(raw: string): string[] {
  return raw
    .split(/[\n,]/)
    .map((s) => s.trim())
    .filter(Boolean)
}

/** A delivery date is valid once it's a parseable YYYY-MM-DD. */
export function isDeliveryDateValid(iso: string): boolean {
  if (!iso) return false
  return !Number.isNaN(new Date(`${iso}T00:00:00`).getTime())
}
