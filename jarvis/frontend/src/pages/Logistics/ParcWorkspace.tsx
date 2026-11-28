import { useSearchParams } from 'react-router-dom'
import { Sun, LayoutGrid, List, CalendarDays, Settings } from 'lucide-react'

import { PageHeader } from '@/components/shared/PageHeader'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import { ParcList } from './Parc'
import { ParcBoard } from './Kanban'
import { Azi } from './Azi'
import { ParcCalendar } from './Calendar'
import { Setari } from './Setari'

export type ParcTab = 'azi' | 'status' | 'parc' | 'calendar' | 'setari'

export const TAB_PARAM = 'tab'
const DEFAULT_TAB: ParcTab = 'parc'

const TAB_CONFIG: { value: ParcTab; label: string; icon: typeof Sun }[] = [
  { value: 'azi', label: 'Azi', icon: Sun },
  { value: 'status', label: 'Status', icon: LayoutGrid },
  { value: 'parc', label: 'Parc', icon: List },
  { value: 'calendar', label: 'Calendar', icon: CalendarDays },
  { value: 'setari', label: 'Setări', icon: Settings },
]

function isParcTab(value: string | null): value is ParcTab {
  return value !== null && TAB_CONFIG.some((t) => t.value === value)
}

/** Single Parc page hosting all five workspace tabs -- Azi · Status · Parc ·
 * Calendar · Setări -- replacing the earlier two-way Listă/Kanban toggle.
 * `status` renders the existing Kanban board (ParcBoard), `parc` the
 * existing register (ParcList); `azi`/`calendar`/`setari` are stubs filled
 * in by later tasks. The active tab lives in the `?tab=` query param
 * (default `azi` when absent/invalid) so Back/refresh restores it --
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

  return (
    <div className="space-y-4">
      <PageHeader
        title="Parc"
        description="Registrul auto și panoul de lucru — mașinile în custodie"
      />

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          {TAB_CONFIG.map(({ value, label, icon: Icon }) => (
            <TabsTrigger key={value} value={value}>
              <Icon className="h-4 w-4" />
              {label}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="azi">
          <Azi />
        </TabsContent>
        <TabsContent value="status">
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
