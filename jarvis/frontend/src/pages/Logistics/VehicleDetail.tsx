import { useParams, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, ExternalLink } from 'lucide-react'
import { EmptyState } from '@/components/shared/EmptyState'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  logisticsApi,
  type FisaVehicle,
  type FisaHistoryRow,
  type FisaTask,
  type FisaCostLine,
  type FisaDocument,
} from '@/api/logistics'
import { historyEventLabel, formatHistoryDiff } from './VehicleDetail.helpers'

// Fișa mașinii — full detail for /app/service/parc/:id. Identity header +
// Istoric / Task-uri / Checklist / Îngrijire (logistics tables) and read-only
// Costuri / Documente reused from CarPark by VIN (empty until Recepție
// confirms a VIN, or if the car isn't in CarPark). "Back" returns to the Parc
// workspace with its filters/sort/tab intact (the querystring is preserved in
// browser history by the Parc row link).

function formatDateTime(value: string | null): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleString('ro-RO', {
    day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  })
}

const CARPARK_EMPTY = 'VIN neconfirmat sau mașina nu există în CarPark.'

export default function VehicleDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const vehicleId = Number(id)

  const { data, isLoading, isError } = useQuery({
    queryKey: ['logistics', 'vehicle', vehicleId],
    queryFn: () => logisticsApi.getVehicleDetail(vehicleId),
    enabled: Number.isFinite(vehicleId),
  })

  const back = (
    <Button variant="ghost" onClick={() => navigate(-1)}>
      <ArrowLeft className="h-4 w-4" />
      Înapoi la Parc
    </Button>
  )

  if (isLoading) {
    return (
      <div className="space-y-4">
        {back}
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }

  if (isError || !data) {
    return (
      <div className="space-y-4">
        {back}
        <EmptyState
          title="Fișa nu a putut fi încărcată"
          description="Vehiculul nu există sau nu ai acces la el."
        />
      </div>
    )
  }

  const { vehicle, history, tasks, care, checklist, carpark } = data

  return (
    <div className="space-y-4">
      <div>{back}</div>
      <IdentityHeader vehicle={vehicle} />

      <Tabs defaultValue="istoric">
        <TabsList>
          <TabsTrigger value="istoric">Istoric</TabsTrigger>
          <TabsTrigger value="taskuri">Task-uri</TabsTrigger>
          <TabsTrigger value="checklist">Checklist</TabsTrigger>
          <TabsTrigger value="ingrijire">Îngrijire</TabsTrigger>
          <TabsTrigger value="costuri">Costuri</TabsTrigger>
          <TabsTrigger value="documente">Documente</TabsTrigger>
        </TabsList>

        <TabsContent value="istoric">
          <IstoricTab history={history} />
        </TabsContent>
        <TabsContent value="taskuri">
          <TasksTab tasks={tasks} empty="Fără task-uri." />
        </TabsContent>
        <TabsContent value="checklist">
          <ChecklistTab items={checklist?.items ?? []} destinatie={checklist?.destinatie} />
        </TabsContent>
        <TabsContent value="ingrijire">
          <TasksTab tasks={care} empty="Fără activități de îngrijire." />
        </TabsContent>
        <TabsContent value="costuri">
          {carpark.matched
            ? <CostsTab costs={carpark.costs} />
            : <EmptyState title="Costuri indisponibile" description={CARPARK_EMPTY} />}
        </TabsContent>
        <TabsContent value="documente">
          {carpark.matched
            ? <DocumentsTab documents={carpark.documents} />
            : <EmptyState title="Documente indisponibile" description={CARPARK_EMPTY} />}
        </TabsContent>
      </Tabs>
    </div>
  )
}

function IdentityHeader({ vehicle }: { vehicle: FisaVehicle }) {
  const bay = [vehicle.location_name, vehicle.position_code].filter(Boolean).join(' / ')
  const sub = [
    vehicle.vin,
    vehicle.order_ref,
    bay || null,
    vehicle.arrived_at ? `sosit ${formatDateTime(vehicle.arrived_at)}` : null,
  ].filter(Boolean).join(' · ')
  return (
    <Card className="p-4 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">{vehicle.model || 'Vehicul'}</h2>
        {vehicle.plate && (
          <span className="rounded bg-muted px-2 py-0.5 font-mono text-sm">{vehicle.plate}</span>
        )}
        <div className="ml-auto flex flex-wrap gap-1">
          {vehicle.destinatie && <Badge variant="outline">{vehicle.destinatie}</Badge>}
          <Badge variant="secondary">{vehicle.etapa_parc}</Badge>
          <Badge>{vehicle.predare}</Badge>
        </div>
      </div>
      <p className="text-sm text-muted-foreground">{sub}</p>
    </Card>
  )
}

function IstoricTab({ history }: { history: FisaHistoryRow[] }) {
  if (!history.length) return <EmptyState title="Fără istoric" description="Nu există evenimente înregistrate." />
  return (
    <Card className="divide-y">
      {history.map((row) => {
        const diff = formatHistoryDiff(row.old_value, row.new_value)
        return (
          <div key={row.id} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 px-4 py-2 text-sm">
            <span className="font-medium">{historyEventLabel(row.event_type)}</span>
            {diff && <span className="text-muted-foreground">{diff}</span>}
            {row.actor && <span className="text-muted-foreground/70">· {row.actor}</span>}
            <span className="ml-auto tabular-nums text-muted-foreground/70">{formatDateTime(row.created_at)}</span>
          </div>
        )
      })}
    </Card>
  )
}

function TasksTab({ tasks, empty }: { tasks: FisaTask[]; empty: string }) {
  if (!tasks.length) return <EmptyState title="Nimic de afișat" description={empty} />
  return (
    <Card className="divide-y">
      {tasks.map((t) => (
        <div key={t.id} className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 px-4 py-2 text-sm">
          <span className="font-medium">{t.action || t.type}</span>
          <Badge variant="outline">{t.type}</Badge>
          <Badge variant="secondary">{t.status}</Badge>
          {t.assignee && <span className="text-muted-foreground/70">· {t.assignee}</span>}
        </div>
      ))}
    </Card>
  )
}

function ChecklistTab({ items, destinatie }: { items: unknown[]; destinatie?: string }) {
  if (!items.length) {
    return <EmptyState title="Fără checklist" description="Nu există un checklist pentru această destinație." />
  }
  return (
    <Card className="space-y-1 p-4">
      {destinatie && <p className="text-xs uppercase text-muted-foreground">Checklist · {destinatie}</p>}
      <ul className="list-disc space-y-1 pl-5 text-sm">
        {items.map((item, i) => <li key={i}>{checklistLabel(item)}</li>)}
      </ul>
    </Card>
  )
}

function checklistLabel(item: unknown): string {
  if (typeof item === 'string') return item
  if (item && typeof item === 'object') {
    const o = item as Record<string, unknown>
    return String(o.label ?? o.text ?? o.name ?? JSON.stringify(item))
  }
  return String(item)
}

function CostsTab({ costs }: { costs: FisaCostLine[] }) {
  if (!costs.length) return <EmptyState title="Fără costuri" description="Nicio linie de cost în CarPark." />
  return (
    <Card className="divide-y">
      {costs.map((c) => (
        <div key={c.id} className="flex flex-wrap items-baseline gap-x-2 px-4 py-2 text-sm">
          <span className="font-medium">{c.description || c.cost_type}</span>
          <Badge variant="outline">{c.cost_type}</Badge>
          {c.planned_amount != null && (
            <span className="ml-auto tabular-nums">{c.planned_amount} {c.currency || ''}</span>
          )}
        </div>
      ))}
    </Card>
  )
}

function DocumentsTab({ documents }: { documents: FisaDocument[] }) {
  if (!documents.length) return <EmptyState title="Fără documente" description="Niciun document în CarPark." />
  return (
    <Card className="divide-y">
      {documents.map((d) => (
        <div key={d.id} className="flex flex-wrap items-baseline gap-x-2 px-4 py-2 text-sm">
          {d.file_url ? (
            <a href={d.file_url} target="_blank" rel="noreferrer" className="flex items-center gap-1 font-medium text-primary hover:underline">
              {d.title || d.document_type}
              <ExternalLink className="h-3 w-3" />
            </a>
          ) : (
            <span className="font-medium">{d.title || d.document_type}</span>
          )}
          <Badge variant="outline">{d.document_type}</Badge>
        </div>
      ))}
    </Card>
  )
}
