import { useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Workflow, Sun, ListChecks, List, CalendarDays, Settings } from 'lucide-react'

import { PageHeader } from '@/components/shared/PageHeader'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { logisticsApi } from '@/api/logistics'
import { useAuthStore } from '@/stores/authStore'
import { useLogisticsStore } from '@/stores/logisticsStore'
import { ParcList } from './Parc'
import { ParcBoard } from './Kanban'
import { StageBoard } from './StageBoard'
import { Azi } from './Azi'
import { ParcCalendar } from './Calendar'
import { Setari } from './Setari'

const ALL_COMPANIES_VALUE = 'all'

export type ParcTab = 'flux' | 'azi' | 'activitati' | 'parc' | 'calendar' | 'setari'

export const TAB_PARAM = 'tab'
const DEFAULT_TAB: ParcTab = 'flux'

// "Flux" (the derived process board) is the PRIMARY operational view and
// shows first; the generic task-Kanban moved to "Activități" for task-level
// work (Phase 2, stage-board design doc).
const TAB_CONFIG: { value: ParcTab; label: string; icon: typeof Sun }[] = [
  { value: 'flux', label: 'Flux', icon: Workflow },
  { value: 'azi', label: 'Azi', icon: Sun },
  { value: 'activitati', label: 'Activități', icon: ListChecks },
  { value: 'parc', label: 'Parc', icon: List },
  { value: 'calendar', label: 'Calendar', icon: CalendarDays },
  { value: 'setari', label: 'Setări', icon: Settings },
]

function isParcTab(value: string | null): value is ParcTab {
  return value !== null && TAB_CONFIG.some((t) => t.value === value)
}

/** Single Parc page hosting the workspace tabs -- Flux · Azi · Activități ·
 * Parc · Calendar · Setări. `flux` (the primary view) renders the derived
 * process stage board (StageBoard); `activitati` the task-Kanban (ParcBoard);
 * `parc` the register (ParcList). The active tab lives in the `?tab=` query
 * param (default `flux` when absent/invalid) so Back/refresh restores it --
 * ParcList's own filter/sort params merge alongside it rather than
 * clobbering it (see Parc.tsx's `withTab` helper). */
export default function ParcWorkspace() {
  const [searchParams, setSearchParams] = useSearchParams()
  const rawTab = searchParams.get(TAB_PARAM)
  const tab: ParcTab = isParcTab(rawTab) ? rawTab : DEFAULT_TAB

  function setTab(next: string) {
    if (!isParcTab(next)) return
    setSearchParams(
      (prev) => {
        const params = new URLSearchParams(prev)
        params.set(TAB_PARAM, next)
        return params
      },
      { replace: true },
    )
  }

  // Tenant switcher ("Toate Companiile") — the per-tab data queries read the
  // selected scope via useLogisticsCompanyScope(); here we only render the
  // picker and persist the choice. Shown only when the caller can see more
  // than one company (Admins: all; others: their actable set).
  const user = useAuthStore((s) => s.user)
  const selectedCompanyId = useLogisticsStore((s) => s.selectedCompanyId)
  const allCompanies = useLogisticsStore((s) => s.allCompanies)
  const setSelectedCompanyId = useLogisticsStore((s) => s.setSelectedCompanyId)
  const setAllCompanies = useLogisticsStore((s) => s.setAllCompanies)

  const { data: companiesData } = useQuery({
    queryKey: ['logistics', 'companies'],
    queryFn: () => logisticsApi.getCompanies(),
    staleTime: 5 * 60 * 1000,
  })
  const companies = companiesData?.companies ?? []
  const effectiveCompanyId = selectedCompanyId ?? user?.company_id ?? null
  const selectValue = allCompanies
    ? ALL_COMPANIES_VALUE
    : effectiveCompanyId != null
      ? String(effectiveCompanyId)
      : ALL_COMPANIES_VALUE

  function handleCompanyChange(value: string) {
    if (value === ALL_COMPANIES_VALUE) {
      setAllCompanies(true)
    } else {
      setAllCompanies(false)
      setSelectedCompanyId(Number(value))
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageHeader
          title="Parc"
          description="Registrul auto și panoul de lucru — mașinile în custodie"
        />
        {companies.length > 1 && (
          <Select value={selectValue} onValueChange={handleCompanyChange}>
            <SelectTrigger className="w-44 sm:w-52">
              <SelectValue placeholder="Companie" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL_COMPANIES_VALUE}>Toate Companiile</SelectItem>
              {companies.map((c) => (
                <SelectItem key={c.id} value={String(c.id)}>
                  {c.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          {TAB_CONFIG.map(({ value, label, icon: Icon }) => (
            <TabsTrigger key={value} value={value}>
              <Icon className="h-4 w-4" />
              {label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="flux">
          <StageBoard />
        </TabsContent>
        <TabsContent value="azi">
          <Azi />
        </TabsContent>
        <TabsContent value="activitati">
          <ParcBoard />
        </TabsContent>
        <TabsContent value="parc">
          <ParcList />
        </TabsContent>
        <TabsContent value="calendar">
          <ParcCalendar />
        </TabsContent>
        <TabsContent value="setari">
          <Setari />
        </TabsContent>
      </Tabs>
    </div>
  )
}
