import { useSearchParams } from 'react-router-dom'
import { List, LayoutGrid } from 'lucide-react'

import { PageHeader } from '@/components/shared/PageHeader'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { ParcList } from './Parc'
import { ParcBoard } from './Kanban'

type ParcView = 'lista' | 'kanban'

const VIEW_PARAM = 'view'

/** Single Parc page hosting both the register (Listă) and the Kanban board
 * behind one Listă/Kanban toggle, replacing the two former separate pages
 * (/app/logistics, /app/logistics/kanban). The active view lives in the
 * `?view=` query param (default `lista` when absent) so Back/refresh
 * restores it -- ParcList's own filter/sort params merge alongside it
 * rather than clobbering it (see Parc.tsx's `withView` helper). */
export default function ParcWorkspace() {
  const [searchParams, setSearchParams] = useSearchParams()
  const view: ParcView = searchParams.get(VIEW_PARAM) === 'kanban' ? 'kanban' : 'lista'

  function setView(next: ParcView) {
    setSearchParams(
      (prev) => {
        const params = new URLSearchParams(prev)
        params.set(VIEW_PARAM, next)
        return params
      },
      { replace: true },
    )
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <PageHeader
          title="Parc"
          description="Registrul auto și panoul de lucru — mașinile în custodie"
        />

        <div className="inline-flex items-center rounded-md border p-0.5" role="group" aria-label="Mod de vizualizare">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-pressed={view === 'lista'}
            className={cn('gap-1.5 rounded-sm', view === 'lista' && 'bg-primary text-primary-foreground hover:bg-primary hover:text-primary-foreground')}
            onClick={() => setView('lista')}
          >
            <List className="h-4 w-4" />
            Listă
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            aria-pressed={view === 'kanban'}
            className={cn('gap-1.5 rounded-sm', view === 'kanban' && 'bg-primary text-primary-foreground hover:bg-primary hover:text-primary-foreground')}
            onClick={() => setView('kanban')}
          >
            <LayoutGrid className="h-4 w-4" />
            Kanban
          </Button>
        </div>
      </div>

      {view === 'lista' ? <ParcList /> : <ParcBoard />}
    </div>
  )
}
