import { create } from 'zustand'

import { useAuthStore } from './authStore'

/**
 * Parc tenant switcher state — the logistics equivalent of carParkStore's
 * company bits. Persisted to localStorage so the selection survives reloads,
 * and kept deliberately tiny (just the acting company + the "Toate
 * Companiile" toggle) since the Parc tabs each fetch their own data.
 */
const SELECTED_COMPANY_KEY = 'logistics-selected-company-id'
const ALL_COMPANIES_KEY = 'logistics-all-companies'

function loadSelectedCompanyId(): number | null {
  try {
    const raw = localStorage.getItem(SELECTED_COMPANY_KEY)
    if (raw != null && raw !== '') {
      const n = Number(raw)
      if (!Number.isNaN(n)) return n
    }
  } catch {
    /* ignore */
  }
  return null
}

function saveSelectedCompanyId(companyId: number | null) {
  try {
    if (companyId == null) localStorage.removeItem(SELECTED_COMPANY_KEY)
    else localStorage.setItem(SELECTED_COMPANY_KEY, String(companyId))
  } catch {
    /* ignore */
  }
}

function loadAllCompanies(): boolean {
  try {
    return localStorage.getItem(ALL_COMPANIES_KEY) === 'true'
  } catch {
    return false
  }
}

function saveAllCompanies(all: boolean) {
  try {
    if (all) localStorage.setItem(ALL_COMPANIES_KEY, 'true')
    else localStorage.removeItem(ALL_COMPANIES_KEY)
  } catch {
    /* ignore */
  }
}

interface LogisticsTenantState {
  /** Acting company (null = use the current user's own company). */
  selectedCompanyId: number | null
  setSelectedCompanyId: (companyId: number | null) => void
  /** "Toate Companiile" — aggregate every company the user may view. When
   * true it overrides selectedCompanyId for all Parc read queries. */
  allCompanies: boolean
  setAllCompanies: (all: boolean) => void
}

export const useLogisticsStore = create<LogisticsTenantState>((set) => ({
  selectedCompanyId: loadSelectedCompanyId(),
  setSelectedCompanyId: (companyId) => {
    saveSelectedCompanyId(companyId)
    set({ selectedCompanyId: companyId })
  },
  allCompanies: loadAllCompanies(),
  setAllCompanies: (all) => {
    saveAllCompanies(all)
    set({ allCompanies: all })
  },
}))

/**
 * The acting company scope every Parc read query sends as `company_id`:
 *   number -> that company
 *   'all'  -> Toate Companiile (backend resolves to the caller's permitted set)
 *   null   -> omit the param; the backend falls back to the user's own company
 *
 * Mirrors CarPark's `companyScope` derivation (selectedCompanyId ??
 * user.company_id, overridden by allCompanies). Every tab calls this so the
 * selection stays in exactly one place and switching it re-fetches all tabs.
 */
export function useLogisticsCompanyScope(): number | 'all' | null {
  const selectedCompanyId = useLogisticsStore((s) => s.selectedCompanyId)
  const allCompanies = useLogisticsStore((s) => s.allCompanies)
  const user = useAuthStore((s) => s.user)
  const effectiveCompanyId = selectedCompanyId ?? user?.company_id ?? null
  return allCompanies ? 'all' : effectiveCompanyId
}
