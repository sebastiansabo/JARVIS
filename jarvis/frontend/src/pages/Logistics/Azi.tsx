import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ListChecks, Warehouse, CalendarClock, AlertTriangle, PlayCircle, Truck } from 'lucide-react'

import { StatCard } from '@/components/shared/StatCard'
import { EmptyState } from '@/components/shared/EmptyState'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Skeleton } from '@/components/ui/skeleton'
import { logisticsApi, type DashboardTaskCard } from '@/api/logistics'
import { useLogisticsCompanyScope } from '@/stores/logisticsStore'
import { formatDueTime } from './Kanban.helpers'
import { extractErrorMessage } from './Parc.helpers'
import {
  AGENDA_FILTER_TABS,
  filterAgendaByStatus,
  etapaBreakdownRows,
  formatTodayHeading,
  statusBadgeVariant,
  fluxAttentionCards,
  type AgendaFilterTab,
} from './Azi.helpers'

function AgendaRow({ task }: { task: DashboardTaskCard }) {
  return (
    <div className="flex items-center gap-3 border-b py-2 text-sm last:border-b-0">
      <span className="w-12 shrink-0 tabular-nums text-muted-foreground">{formatDueTime(task.due_at)}</span>
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{task.title}</p>
        <p className="truncate text-xs text-muted-foreground">
          {task.vehicle_model || '—'} <span className="text-muted-foreground/60">·</span> {task.order_ref}
        </p>
      </div>
      <Badge variant={statusBadgeVariant(task.status)} className="shrink-0">{task.status}</Badge>
    </div>
  )
}

function InLucruHero({ task }: { task: DashboardTaskCard | null }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-sm">
          <PlayCircle className="h-4 w-4 text-muted-foreground" />
          Activitate în lucru
        </CardTitle>
      </CardHeader>
      <CardContent>
        {task ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="font-medium">{task.title}</p>
              <p className="text-sm text-muted-foreground">
                {task.vehicle_model || '—'} <span className="text-muted-foreground/60">·</span> {task.order_ref}
                {task.assignee && (
                  <>
                    <span className="text-muted-foreground/60"> · </span>
                    {task.assignee}
                  </>
                )}
              </p>
            </div>
            <Badge variant="outline">{task.type}</Badge>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">Niciun task „În lucru" momentan.</p>
        )}
      </CardContent>
    </Card>
  )
}

function SituatiaParcului({ situatiaParcului }: { situatiaParcului: Record<string, number> | undefined }) {
  const rows = etapaBreakdownRows(situatiaParcului)
  const total = rows.reduce((sum, row) => sum + row.count, 0)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">Situația parcului</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {total === 0 ? (
          <p className="text-sm text-muted-foreground">Niciun vehicul în custodie momentan.</p>
        ) : (
          rows.map((row) => (
            <div key={row.etapa} className="space-y-1">
              <div className="flex items-center justify-between text-sm">
                <span>{row.etapa}</span>
                <span className="tabular-nums text-muted-foreground">{row.count}</span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-primary transition-all"
                  style={{ width: `${row.pct}%` }}
                />
              </div>
            </div>
          ))
        )}
      </CardContent>
    </Card>
  )
}

/** The Azi (today) landing-dashboard tab of the unified Parc workspace
 * (ParcWorkspace.tsx owns the page-level title + the Azi/Status/Parc/
 * Calendar/Setări tab bar; this renders only the `azi` tab's own content).
 * One aggregate fetch (`GET /api/logistics/today`, see
 * jarvis/logistics/routes/dashboard.py) backs the 4 stat cards, the
 * "Activitate în lucru" hero, "Agenda zilei" (client-side status-filtered --
 * no separate fetch per tab), and "Situația parcului". */
export function Azi() {
  const [agendaFilter, setAgendaFilter] = useState<AgendaFilterTab>('Toate')
  const scope = useLogisticsCompanyScope()

  const { data, isPending, error } = useQuery({
    queryKey: ['logistics', 'today', scope],
    queryFn: () => logisticsApi.getToday(scope),
  })

  const agenda = data?.agenda ?? []
  const visibleAgenda = filterAgendaByStatus(agenda, agendaFilter)

  if (error) {
    return <EmptyState title="Eroare la încărcare" description={extractErrorMessage(error)} />
  }

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">Azi în parc</h2>
        <p className="text-sm capitalize text-muted-foreground">{formatTodayHeading()}</p>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatCard
          title="Activități de azi"
          value={data?.activitati_azi.length ?? 0}
          icon={<ListChecks />}
          isLoading={isPending}
        />
        <StatCard
          title="Mașini în custodie"
          value={data?.masini_in_custodie ?? 0}
          icon={<Warehouse />}
          isLoading={isPending}
        />
        <StatCard
          title="Programări azi"
          value={data?.programari_azi ?? 0}
          icon={<CalendarClock />}
          isLoading={isPending}
        />
        <StatCard
          title="Mașini cu blocaje"
          value={data?.blocaje ?? 0}
          icon={<AlertTriangle />}
          isLoading={isPending}
        />
      </div>

      {/* Task 12: Flux-01 attention counts. */}
      <div>
        <h3 className="mb-2 flex items-center gap-1.5 text-sm font-medium text-muted-foreground">
          <Truck className="h-4 w-4" /> Flux livrare
        </h3>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {fluxAttentionCards(data?.flux).map((card) => (
            <StatCard key={card.key} title={card.title} value={card.value} isLoading={isPending} />
          ))}
        </div>
      </div>

      {isPending ? (
        <Skeleton className="h-24 w-full rounded-lg" />
      ) : (
        <InLucruHero task={data?.activitate_in_lucru ?? null} />
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">Agenda zilei</CardTitle>
          </CardHeader>
          <CardContent>
            <Tabs value={agendaFilter} onValueChange={(v) => setAgendaFilter(v as AgendaFilterTab)}>
              <TabsList>
                {AGENDA_FILTER_TABS.map((tab) => (
                  <TabsTrigger key={tab} value={tab}>{tab}</TabsTrigger>
                ))}
              </TabsList>
            </Tabs>

            <div className="mt-3">
              {isPending ? (
                <div className="space-y-2">
                  {[0, 1, 2].map((i) => <Skeleton key={i} className="h-10 w-full" />)}
                </div>
              ) : visibleAgenda.length === 0 ? (
                <EmptyState
                  title="Nicio activitate"
                  description="Nicio activitate nu corespunde filtrului curent."
                  className="py-6"
                />
              ) : (
                visibleAgenda.map((task) => <AgendaRow key={task.id} task={task} />)
              )}
            </div>
          </CardContent>
        </Card>

        {isPending ? (
          <Skeleton className="h-48 w-full rounded-lg" />
        ) : (
          <SituatiaParcului situatiaParcului={data?.situatia_parcului} />
        )}
      </div>
    </div>
  )
}
