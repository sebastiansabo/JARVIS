// Pure helpers for the yard reception lookup (Task 10), extracted so the VIN
// normalization + outcome wording can be unit-tested without mounting React
// (ReceptionLookup.helpers.test.ts). No side effects, no API calls.
import type { ReceptionMatch } from '@/api/logistics'

/** Uppercase a scanned/typed VIN and drop anything that isn't a VIN char
 *  (spaces, dashes a scanner might inject). */
export function normalizeVin(raw: string): string {
  return raw.toUpperCase().replace(/[^A-Z0-9]/g, '')
}

/** A VIN is "complete" (ready to look up / auto-search a scan) at 17 chars. */
export function isCompleteVin(raw: string): boolean {
  return normalizeVin(raw).length === 17
}

export type OutcomeTone = 'ready' | 'done' | 'warn'

export interface ReceptionOutcome {
  label: string
  hint: string
  tone: OutcomeTone
}

/** Plain-language wording for each of the four lookup outcomes (R1/R2). */
export function receptionOutcome(match: ReceptionMatch): ReceptionOutcome {
  switch (match) {
    case 'tranzit':
      return {
        label: 'În tranzit — gata de recepție',
        hint: 'Mașina este așteptată. Deschide recepția pentru a o confirma.',
        tone: 'ready',
      }
    case 'parc':
      return {
        label: 'Deja recepționată',
        hint: 'Mașina a fost deja recepționată la dealer. Deschide fișa pentru detalii.',
        tone: 'done',
      }
    case 'curtici':
      return {
        label: 'În stocul Curtici',
        hint: 'VIN găsit doar în stocul Curtici. Recepționează în clarificare; Dispo va confirma poziția.',
        tone: 'warn',
      }
    case 'none':
    default:
      return {
        label: 'VIN necunoscut',
        hint: 'VIN-ul nu există în Parc. Recepționează în clarificare; Dispo va clarifica poziția.',
        tone: 'warn',
      }
  }
}

/** "Recepționează în clarificare" is offered only when the VIN isn't already a
 *  known in-transit or received car. */
export function canClarify(match: ReceptionMatch): boolean {
  return match === 'none' || match === 'curtici'
}
