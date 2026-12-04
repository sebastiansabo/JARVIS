import { createContext, useContext, useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  ArrowLeft, Car, MapPin, KeyRound, Plus, Trash2, ExternalLink, Clock, Wrench, TriangleAlert,
  GripVertical, FileText, Receipt, Camera, Star,
} from 'lucide-react'
import {
  DndContext, closestCenter, PointerSensor, useSensor, useSensors, type DragEndEvent,
} from '@dnd-kit/core'
import { SortableContext, rectSortingStrategy, useSortable, arrayMove } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { EmptyState } from '@/components/shared/EmptyState'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import {
  logisticsApi,
  type FisaVehicle, type FisaTask, type FisaHistoryRow,
  type LogisticsCost, type LogisticsDocument, type LogisticsPhoto, type LogisticsDamage,
  type CareTaskMode,
} from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'
import { historyEventLabel, formatHistoryDiff } from './VehicleDetail.helpers'

// Fișa mașinii — the car's full profile. A Dash-first overview (identity +
// custody + activity + the editable Costuri/Documente, as drag-to-reorder
// cards), with Pregătire, Îngrijire and Istoric alongside it.
// Îngrijire/Costuri/Documente are editable only on an own-company car
// (can_write); cross-company views are read-only.

function fmtDate(value: string | null | undefined): string {
  if (!value) return '—'
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  return d.toLocaleString('ro-RO', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

// Only ever link to http(s) — a stored URL must never become a javascript:/data:
// href. The backend already enforces http(s) for logistics documents; this is
// defense-in-depth at the render boundary.
function safeHref(url: string | null | undefined): string | null {
  if (!url) return null
  try {
    const p = new URL(url, window.location.origin)
    return p.protocol === 'http:' || p.protocol === 'https:' ? p.href : null
  } catch {
    return null
  }
}

// Mirrors the register's doc_alert window (30 days). Keep in sync with
// logistics/repositories/vehicle_repository._EXPIRY_WARN_DAYS.
function docExpiryStatus(expiresOn: string | null): 'none' | 'expiring' | 'expired' {
  if (!expiresOn) return 'none'
  const exp = new Date(`${expiresOn}T00:00:00`)
  if (Number.isNaN(exp.getTime())) return 'none'
  const today = new Date(); today.setHours(0, 0, 0, 0)
  const warn = new Date(today); warn.setDate(warn.getDate() + 30)
  if (exp < today) return 'expired'
  return exp <= warn ? 'expiring' : 'none'
}

export default function VehicleDetail() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const vehicleId = Number(id)

  const { data, isLoading, isError } = useQuery({
    queryKey: ['logistics', 'vehicle', vehicleId],
    queryFn: () => logisticsApi.getVehicleDetail(vehicleId),
    enabled: Number.isFinite(vehicleId),
  })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['logistics', 'vehicle', vehicleId] })
  const [tab, setTab] = useState('dash')
  const [cols, setCols] = useState(loadDashCols)
  const pickCols = (n: number) => {
    setCols(n)
    try { localStorage.setItem(DASH_COLS_KEY, String(n)) } catch { /* ignore */ }
  }

  const back = (
    <Button variant="ghost" size="sm" className="-ml-2 text-muted-foreground" onClick={() => navigate(-1)}>
      <ArrowLeft className="h-4 w-4" /> Parc auto
    </Button>
  )

  if (isLoading) {
    return <div className="space-y-4">{back}<Skeleton className="h-28 w-full" /><Skeleton className="h-96 w-full" /></div>
  }
  if (isError || !data) {
    return (
      <div className="space-y-4">{back}
        <EmptyState title="Fișa nu a putut fi încărcată" description="Vehiculul nu există sau nu ai acces la el." />
      </div>
    )
  }

  const { vehicle, tasks, care, history, checklist, logistics_costs, logistics_documents, carpark, can_write } = data
  const subtitle = [vehicle.order_ref, vehicle.destinatie].filter(Boolean).join(' · ')

  return (
    <div className="space-y-3">
      {back}

      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
        <h1 className="text-2xl font-bold tracking-tight">{vehicle.model || 'Vehicul'}</h1>
        {subtitle && <span className="text-sm text-muted-foreground">{subtitle}</span>}
        <StatusTag icon={<Car className="h-3.5 w-3.5" />} value={vehicle.etapa_parc}
          className={vehicle.etapa_parc === 'În stoc'
            ? 'border-transparent bg-emerald-500/15 text-emerald-700 dark:text-emerald-400'
            : undefined} />
        <StatusTag icon={<MapPin className="h-3.5 w-3.5" />}
          value={vehicle.location_name || vehicle.destinatie || '—'} />
        <StatusTag icon={<KeyRound className="h-3.5 w-3.5" />} value={vehicle.predare}
          className={vehicle.predare === 'Predat'
            ? 'border-transparent bg-emerald-500/15 text-emerald-700 dark:text-emerald-400'
            : 'border-transparent bg-amber-500/15 text-amber-700 dark:text-amber-500'} />
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <TabsList>
            <TabsTrigger value="dash">Dash</TabsTrigger>
            <TabsTrigger value="pregatire">Pregătire</TabsTrigger>
            <TabsTrigger value="ingrijire">Îngrijire</TabsTrigger>
            <TabsTrigger value="poze">Poze & Daune</TabsTrigger>
            <TabsTrigger value="istoric">Istoric</TabsTrigger>
          </TabsList>
          {tab === 'dash' && <DashColsSelector cols={cols} onChange={pickCols} />}
        </div>

        <TabsContent value="dash">
          <DashGrid cols={cols} cards={[
            { id: 'date', node: <DateVehiculCard vehicle={vehicle} /> },
            { id: 'poza', node: <PhotoCard photos={data.logistics_photos} /> },
            { id: 'custodie', node: <CustodieCard vehicle={vehicle} checklist={checklist} /> },
            { id: 'activitati', node: <ActivitatiCard tasks={tasks} /> },
            { id: 'costuri', node: (
              <CosturiCard
                costs={logistics_costs} carparkCount={carpark.costs.length} canWrite={can_write}
                vehicleId={vehicleId} onChanged={invalidate} />
            ) },
            { id: 'documente', node: (
              <DocumenteCard
                documents={logistics_documents} carparkCount={carpark.documents.length} canWrite={can_write}
                vehicleId={vehicleId} onChanged={invalidate} />
            ) },
          ]} />
        </TabsContent>

        <TabsContent value="pregatire">
          <PregatireTab checklist={checklist} tasks={tasks} />
        </TabsContent>

        <TabsContent value="ingrijire">
          <IngrijireTab care={care} canWrite={can_write} vehicleId={vehicleId} onChanged={invalidate} />
        </TabsContent>

        <TabsContent value="poze">
          <PozeDauneTab
            photos={data.logistics_photos} damages={data.logistics_damages}
            canWrite={can_write} vehicleId={vehicleId} onChanged={invalidate} />
        </TabsContent>

        <TabsContent value="istoric">
          <IstoricTab history={history} />
        </TabsContent>
      </Tabs>
    </div>
  )
}

// Dash cards are drag-to-reorder; the chosen order is a per-browser preference
// kept in localStorage. Unknown saved ids are dropped and new ones appended, so
// adding/removing a card never leaves a stale layout.
const DASH_ORDER_KEY = 'logistics.fisa.dashOrder.v2'

function loadDashOrder(ids: string[]): string[] {
  try {
    const saved = JSON.parse(localStorage.getItem(DASH_ORDER_KEY) || 'null')
    if (Array.isArray(saved)) {
      const known = saved.filter((id): id is string => typeof id === 'string' && ids.includes(id))
      return [...known, ...ids.filter((id) => !known.includes(id))]
    }
  } catch { /* ignore malformed storage */ }
  return ids
}

// Column count is a per-browser preference too. Static class strings (not
// `grid-cols-${n}`) so Tailwind's JIT actually generates them.
const DASH_COLS_KEY = 'logistics.fisa.dashCols.v1'
const COL_OPTIONS = [2, 3, 4] as const
const COL_CLASS: Record<number, string> = {
  2: 'sm:grid-cols-2',
  3: 'sm:grid-cols-2 lg:grid-cols-3',
  4: 'sm:grid-cols-2 lg:grid-cols-4',
}

function loadDashCols(): number {
  try {
    const n = Number(localStorage.getItem(DASH_COLS_KEY))
    if (COL_OPTIONS.includes(n as 2 | 3 | 4)) return n
  } catch { /* ignore */ }
  return 3
}

function DashColsSelector({ cols, onChange }: { cols: number; onChange: (n: number) => void }) {
  return (
    <div className="flex items-center gap-2">
      <span className="text-xs text-muted-foreground">Coloane</span>
      <div className="inline-flex rounded-lg border border-border/60 p-0.5">
        {COL_OPTIONS.map((n) => (
          <button
            key={n} type="button" onClick={() => onChange(n)}
            aria-pressed={cols === n}
            className={`h-7 w-7 rounded-md text-sm font-medium transition ${
              cols === n ? 'bg-muted text-foreground' : 'text-muted-foreground hover:text-foreground'
            }`}
          >{n}</button>
        ))}
      </div>
    </div>
  )
}

function DashGrid({ cards, cols }: { cards: { id: string; node: React.ReactNode }[]; cols: number }) {
  const ids = cards.map((c) => c.id)
  const [order, setOrder] = useState(() => loadDashOrder(ids))
  const byId = new Map(cards.map((c) => [c.id, c.node]))
  // distance:8 so a click inside a card (buttons, links) still fires — a drag
  // only begins once the pointer actually moves.
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 8 } }))

  const onDragEnd = ({ active, over }: DragEndEvent) => {
    if (!over || active.id === over.id) return
    const next = arrayMove(order, order.indexOf(String(active.id)), order.indexOf(String(over.id)))
    setOrder(next)
    try { localStorage.setItem(DASH_ORDER_KEY, JSON.stringify(next)) } catch { /* ignore */ }
  }

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
      <SortableContext items={order} strategy={rectSortingStrategy}>
        <div className={`grid items-stretch gap-3 ${COL_CLASS[cols]}`}>
          {order.map((id) => <SortableCard key={id} id={id}>{byId.get(id)}</SortableCard>)}
        </div>
      </SortableContext>
    </DndContext>
  )
}

// The sortable listeners live out here, but the drag handle wants to render
// inline with each card's title (inside SectionCard). Context passes them down
// so the handle sits in the header without prop-drilling through every card.
type DragHandleProps = {
  attributes: React.HTMLAttributes<HTMLElement>
  listeners: Record<string, (event: unknown) => void> | undefined
}
const DragHandleContext = createContext<DragHandleProps | null>(null)

function DragHandle() {
  const ctx = useContext(DragHandleContext)
  if (!ctx) return null
  return (
    <button
      type="button" {...ctx.attributes} {...ctx.listeners}
      aria-label="Trage pentru a reordona"
      className="shrink-0 touch-none cursor-grab rounded text-muted-foreground/30 transition hover:text-muted-foreground active:cursor-grabbing"
    >
      <GripVertical className="h-4 w-4" />
    </button>
  )
}

function SortableCard({ id, children }: { id: string; children: React.ReactNode }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id })
  const style = { transform: CSS.Transform.toString(transform), transition }
  return (
    <div
      ref={setNodeRef} style={style}
      // flat at rest; a whisper of elevation only while lifted (Apple's deference)
      className={`h-full rounded-2xl ${isDragging ? 'z-10 opacity-85 shadow-xl' : ''}`}
    >
      <DragHandleContext.Provider value={{ attributes, listeners } as DragHandleProps}>
        {children}
      </DragHandleContext.Provider>
    </div>
  )
}

function StatusTag({ icon, value, className }: { icon: React.ReactNode; value: string; className?: string }) {
  return (
    <Badge variant="secondary" className={`gap-1 font-normal ${className ?? ''}`}>
      {icon}
      {value || '—'}
    </Badge>
  )
}

// Soft per-card icon tints — Apple Settings' colored-glyph vocabulary. Low-fill
// (/10) so colour identifies without shouting; each Dash card gets its own hue.
const TINTS = {
  blue: 'bg-blue-500/10 text-blue-600 dark:text-blue-400',
  violet: 'bg-violet-500/10 text-violet-600 dark:text-violet-400',
  amber: 'bg-amber-500/10 text-amber-600 dark:text-amber-500',
  teal: 'bg-teal-500/10 text-teal-600 dark:text-teal-400',
  emerald: 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400',
  indigo: 'bg-indigo-500/10 text-indigo-600 dark:text-indigo-400',
  rose: 'bg-rose-500/10 text-rose-600 dark:text-rose-400',
} as const

// Semantic status colour — the one place colour must carry meaning, not decorate.
function taskStatusClass(status: string): string {
  if (status === 'Finalizat') return 'border-transparent bg-emerald-500/15 text-emerald-700 dark:text-emerald-400'
  if (status === 'În lucru') return 'border-transparent bg-blue-500/15 text-blue-700 dark:text-blue-400'
  return 'border-transparent bg-muted text-muted-foreground'
}

function SectionCard({ title, icon, tint = 'blue', action, children }: {
  title: string; icon?: React.ReactNode; tint?: keyof typeof TINTS
  action?: React.ReactNode; children: React.ReactNode
}) {
  return (
    <Card className="h-full gap-0 rounded-2xl border-border/60 p-4 shadow-none">
      <div className="mb-2 flex min-h-7 items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2">
          {icon && (
            <span className={`grid h-6 w-6 shrink-0 place-items-center rounded-lg ${TINTS[tint]}`}>{icon}</span>
          )}
          <h2 className="truncate text-sm font-semibold tracking-tight">{title}</h2>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {action}
          <DragHandle />
        </div>
      </div>
      {children}
    </Card>
  )
}

function InfoRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-border/40 py-1.5 text-sm leading-tight last:border-b-0">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-medium tabular-nums">{value}</span>
    </div>
  )
}

function DateVehiculCard({ vehicle }: { vehicle: FisaVehicle }) {
  const bay = [vehicle.location_name, vehicle.position_code].filter(Boolean).join(' / ')
  return (
    <SectionCard title="Date vehicul" icon={<Car className="h-3.5 w-3.5" />} tint="blue">
      <InfoRow label="VIN" value={vehicle.vin || 'De confirmat la recepție'} />
      <InfoRow label="Comandă" value={vehicle.order_ref} />
      <InfoRow label="Număr auto" value={vehicle.plate || '—'} />
      <InfoRow label="Destinație" value={vehicle.destinatie || '—'} />
      <InfoRow label="Locație" value={bay || '—'} />
      <InfoRow label="Actualizat" value={fmtDate(vehicle.updated_at)} />
      <InfoRow label="ETA" value={fmtDate(vehicle.eta)} />
    </SectionCard>
  )
}

function PhotoCard({ photos }: { photos: LogisticsPhoto[] }) {
  // the chosen cover wins; otherwise the first photo with a safe (http/s) URL
  const cover = photos.find((p) => p.is_cover && safeHref(p.url)) ?? photos.find((p) => safeHref(p.url))
  const src = cover ? safeHref(cover.url) : null
  return (
    <SectionCard title="Poză vehicul" icon={<Camera className="h-3.5 w-3.5" />} tint="rose">
      {src ? (
        <img
          src={src} alt={cover?.caption || 'Poză vehicul'} loading="lazy"
          className="aspect-video w-full rounded-lg border border-border/60 bg-muted/40 object-contain object-center"
        />
      ) : (
        <div className="grid aspect-video w-full place-items-center rounded-lg border border-dashed border-border/60 text-sm text-muted-foreground">
          Fără poză
        </div>
      )}
    </SectionCard>
  )
}

function CustodieCard({ vehicle, checklist }: { vehicle: FisaVehicle; checklist: { items: unknown[] } | null }) {
  const cf = (vehicle.confirmed_fields || {}) as Record<string, unknown>
  const val = (v: unknown) => (v == null || v === '' ? '—' : String(v))
  const conditions = (checklist?.items ?? []).map((i) => (typeof i === 'string' ? i : JSON.stringify(i)))
  return (
    <SectionCard title="Custodie și predare" icon={<KeyRound className="h-3.5 w-3.5" />} tint="violet">
      <InfoRow label="Recepționat" value={vehicle.arrived_at ? fmtDate(vehicle.arrived_at) : '—'} />
      <InfoRow label="Chei" value={val(cf.keys)} />
      <InfoRow label="Stare constatată" value={val(cf.condition)} />
      <InfoRow label="Predare efectivă" value={vehicle.predare === 'Predat' ? 'Da' : '—'} />
      {conditions.length > 0 && (
        <div className="mt-3">
          <p className="mb-1.5 text-sm font-medium">Condiții de predare</p>
          <ul className="space-y-1">
            {conditions.map((c, i) => (
              <li key={i} className="flex items-center gap-1.5 text-sm text-amber-600 dark:text-amber-500">
                <Clock className="h-3.5 w-3.5 shrink-0" /> {c}
              </li>
            ))}
          </ul>
        </div>
      )}
    </SectionCard>
  )
}

function TaskLine({ task }: { task: FisaTask }) {
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-border/50 py-1 text-sm last:border-b-0">
      <span className="font-medium">{task.action || task.type}</span>
      <span className="text-xs text-muted-foreground">
        {task.assignee}{task.due_at ? ` · ${fmtDate(task.due_at)}` : ''}
      </span>
      <Badge variant="outline" className={`ml-auto ${taskStatusClass(task.status)}`}>{task.status}</Badge>
    </div>
  )
}

function ActivitatiCard({ tasks }: { tasks: FisaTask[] }) {
  const open = tasks.filter((t) => t.status !== 'Finalizat')
  return (
    <SectionCard title="Activități" icon={<Wrench className="h-3.5 w-3.5" />} tint="amber">
      {open.length === 0
        ? <p className="py-1.5 text-sm text-muted-foreground">Fără activități.</p>
        : open.map((t) => <TaskLine key={t.id} task={t} />)}
    </SectionCard>
  )
}

function CosturiCard({ costs, carparkCount, canWrite, vehicleId, onChanged }: {
  costs: LogisticsCost[]; carparkCount: number; canWrite: boolean; vehicleId: number; onChanged: () => void
}) {
  const [open, setOpen] = useState(false)
  const del = useMutation({
    mutationFn: (costId: number) => logisticsApi.deleteCost(costId),
    onSuccess: () => { toast.success('Cost șters.'); onChanged() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  return (
    <SectionCard title="Costuri" icon={<Receipt className="h-3.5 w-3.5" />} tint="emerald" action={canWrite && (
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Adaugă cost</Button>
    )}>
      {costs.length === 0
        ? <p className="py-1.5 text-sm text-muted-foreground">Fără costuri de logistică.</p>
        : costs.map((c) => (
          <div key={c.id} className="flex items-center gap-2 border-b border-border/50 py-1 text-sm last:border-b-0">
            <span className="font-medium">{c.description || c.cost_type}</span>
            <Badge variant="outline">{c.cost_type}</Badge>
            <span className="ml-auto tabular-nums">{c.amount ?? 0} {c.currency || ''}</span>
            {canWrite && (
              <Button size="icon" variant="ghost" className="h-7 w-7 text-muted-foreground"
                onClick={() => del.mutate(c.id)} aria-label="Șterge cost">
                <Trash2 className="h-4 w-4" />
              </Button>
            )}
          </div>
        ))}
      {carparkCount > 0 && (
        <p className="mt-2 text-xs text-muted-foreground">+ {carparkCount} costuri din CarPark (doar citire)</p>
      )}
      {open && <AddCostDialog vehicleId={vehicleId} onClose={() => setOpen(false)} onDone={onChanged} />}
    </SectionCard>
  )
}

function AddCostDialog({ vehicleId, onClose, onDone }: { vehicleId: number; onClose: () => void; onDone: () => void }) {
  const [form, setForm] = useState({ cost_type: '', amount: '', currency: 'RON', description: '', incurred_on: '' })
  const add = useMutation({
    mutationFn: () => logisticsApi.addCost(vehicleId, {
      cost_type: form.cost_type.trim(),
      amount: form.amount ? Number(form.amount) : 0,
      currency: form.currency,
      description: form.description.trim() || undefined,
      incurred_on: form.incurred_on || undefined,
    }),
    onSuccess: () => { toast.success('Cost adăugat.'); onDone(); onClose() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  const valid = form.cost_type.trim().length > 0
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Adaugă cost</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="cost-type">Tip cost</Label>
            <Input id="cost-type" value={form.cost_type} placeholder="ex. transport, RAR, cosmetică"
              onChange={(e) => setForm({ ...form, cost_type: e.target.value })} autoFocus />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="cost-amount">Sumă</Label>
              <Input id="cost-amount" type="number" value={form.amount}
                onChange={(e) => setForm({ ...form, amount: e.target.value })} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="cost-currency">Monedă</Label>
              <select id="cost-currency" className="h-9 w-full rounded-md border bg-background px-2 text-sm"
                value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value })}>
                <option>RON</option><option>EUR</option>
              </select>
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="cost-desc">Descriere</Label>
            <Input id="cost-desc" value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="cost-date">Data</Label>
            <Input id="cost-date" type="date" value={form.incurred_on}
              onChange={(e) => setForm({ ...form, incurred_on: e.target.value })} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={add.isPending}>Anulează</Button>
          <Button onClick={() => add.mutate()} disabled={!valid || add.isPending}>Adaugă</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function DocumenteCard({ documents, carparkCount, canWrite, vehicleId, onChanged }: {
  documents: LogisticsDocument[]; carparkCount: number; canWrite: boolean; vehicleId: number; onChanged: () => void
}) {
  const [open, setOpen] = useState(false)
  const del = useMutation({
    mutationFn: (docId: number) => logisticsApi.deleteDocument(docId),
    onSuccess: () => { toast.success('Document șters.'); onChanged() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  return (
    <SectionCard title="Documente" icon={<FileText className="h-3.5 w-3.5" />} tint="indigo" action={canWrite && (
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}><Plus className="h-4 w-4" /> Încarcă document</Button>
    )}>
      {documents.length === 0
        ? <p className="py-1.5 text-sm text-muted-foreground">Fără documente de logistică.</p>
        : documents.map((d) => (
          <div key={d.id} className="flex items-center gap-2 border-b border-border/50 py-1 text-sm last:border-b-0">
            {safeHref(d.file_url)
              ? <a href={safeHref(d.file_url)!} target="_blank" rel="noopener noreferrer"
                  className="flex items-center gap-1 font-medium text-primary hover:underline">
                  {d.title || d.document_type}<ExternalLink className="h-3 w-3" /></a>
              : <span className="font-medium">{d.title || d.document_type}</span>}
            <Badge variant="outline">{d.document_type}</Badge>
            {d.expires_on && (() => {
              // valid = green, close-to-expiry = yellow, past = red
              const cfg = {
                expired: { label: 'expirat', cls: 'bg-red-500/15 text-red-700 dark:text-red-400' },
                expiring: { label: 'expiră curând', cls: 'bg-amber-500/15 text-amber-700 dark:text-amber-500' },
                none: { label: 'valabil', cls: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400' },
              }[docExpiryStatus(d.expires_on)]
              return <Badge variant="outline" className={`border-transparent ${cfg.cls}`}>{cfg.label}</Badge>
            })()}
            {canWrite && (
              <Button size="icon" variant="ghost" className="ml-auto h-7 w-7 text-muted-foreground"
                onClick={() => del.mutate(d.id)} aria-label="Șterge document">
                <Trash2 className="h-4 w-4" />
              </Button>
            )}
          </div>
        ))}
      {carparkCount > 0 && (
        <p className="mt-2 text-xs text-muted-foreground">+ {carparkCount} documente din CarPark (doar citire)</p>
      )}
      {open && <UploadDocumentDialog vehicleId={vehicleId} onClose={() => setOpen(false)} onDone={onChanged} />}
    </SectionCard>
  )
}

function UploadDocumentDialog({ vehicleId, onClose, onDone }: { vehicleId: number; onClose: () => void; onDone: () => void }) {
  const [documentType, setDocumentType] = useState('')
  const [title, setTitle] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [expiresOn, setExpiresOn] = useState('')
  const upload = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('document_type', documentType.trim())
      if (title.trim()) fd.append('title', title.trim())
      if (expiresOn) fd.append('expires_on', expiresOn)
      if (file) fd.append('file', file)
      return logisticsApi.uploadDocument(vehicleId, fd)
    },
    onSuccess: () => { toast.success('Document încărcat.'); onDone(); onClose() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  const valid = documentType.trim().length > 0 && file != null
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Încarcă document</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="doc-type">Tip document</Label>
            <Input id="doc-type" value={documentType} placeholder="ex. talon, CIV, factură"
              onChange={(e) => setDocumentType(e.target.value)} autoFocus />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="doc-title">Titlu</Label>
            <Input id="doc-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="doc-file">Fișier</Label>
            <Input id="doc-file" type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="doc-expires">Expiră la</Label>
            <Input id="doc-expires" type="date" value={expiresOn} onChange={(e) => setExpiresOn(e.target.value)} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={upload.isPending}>Anulează</Button>
          <Button onClick={() => upload.mutate()} disabled={!valid || upload.isPending}>Încarcă</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function PregatireTab({ checklist, tasks }: { checklist: { destinatie: string; items: unknown[] } | null; tasks: FisaTask[] }) {
  const prep = tasks.filter((t) => ['Recepție', 'Documente', 'Pregătire'].includes(t.type))
  const items = (checklist?.items ?? []).map((i) => (typeof i === 'string' ? i : JSON.stringify(i)))
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <SectionCard title={`Checklist${checklist?.destinatie ? ` · ${checklist.destinatie}` : ''}`}>
        {items.length === 0
          ? <p className="py-1.5 text-sm text-muted-foreground">Fără checklist pentru această destinație.</p>
          : <ul className="list-disc space-y-1 pl-5 text-sm">{items.map((it, i) => <li key={i}>{it}</li>)}</ul>}
      </SectionCard>
      <SectionCard title="Task-uri de pregătire">
        {prep.length === 0
          ? <p className="py-1.5 text-sm text-muted-foreground">Fără task-uri.</p>
          : prep.map((t) => <TaskLine key={t.id} task={t} />)}
      </SectionCard>
    </div>
  )
}

function IngrijireTab({ care, canWrite, vehicleId, onChanged }: {
  care: FisaTask[]; canWrite: boolean; vehicleId: number; onChanged: () => void
}) {
  const [open, setOpen] = useState(false)
  return (
    <SectionCard title="Îngrijire" action={canWrite && (
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}><Wrench className="h-4 w-4" /> Adaugă îngrijire</Button>
    )}>
      {care.length === 0
        ? <p className="py-1.5 text-sm text-muted-foreground">Fără activități de îngrijire.</p>
        : care.map((t) => <TaskLine key={t.id} task={t} />)}
      {open && <AddCareDialog vehicleId={vehicleId} onClose={() => setOpen(false)} onDone={onChanged} />}
    </SectionCard>
  )
}

function AddCareDialog({ vehicleId, onClose, onDone }: { vehicleId: number; onClose: () => void; onDone: () => void }) {
  const [mode, setMode] = useState<CareTaskMode>('done')
  const [action, setAction] = useState('')
  const [value, setValue] = useState('')
  const [unit, setUnit] = useState('V')
  const [dueAt, setDueAt] = useState('')
  const save = useMutation({
    mutationFn: () => logisticsApi.createCareTask(vehicleId, {
      action: action.trim(), mode,
      measured: mode === 'done' && value ? { value: Number(value), unit } : undefined,
      dueAt: mode === 'schedule' ? dueAt : undefined,
    }),
    onSuccess: () => { toast.success('Îngrijire adăugată.'); onDone(); onClose() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  const valid = action.trim().length > 0 && (mode === 'done' || dueAt.length > 0)
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Adaugă îngrijire</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <div className="flex gap-0.5 rounded-lg bg-muted p-0.5">
            {([['done', 'Efectuat acum'], ['schedule', 'Programează']] as const).map(([m, label]) => (
              <button key={m} type="button" onClick={() => setMode(m)}
                className={`flex-1 rounded-md px-3 py-1 text-sm font-medium ${mode === m ? 'bg-background shadow-sm' : 'text-muted-foreground'}`}>
                {label}
              </button>
            ))}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="care-action">Acțiune</Label>
            <Input id="care-action" value={action} placeholder="ex. Verificare baterie 12V"
              onChange={(e) => setAction(e.target.value)} autoFocus />
          </div>
          {mode === 'done' ? (
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5">
                <Label htmlFor="care-value">Rezultat măsurat</Label>
                <Input id="care-value" type="number" value={value} onChange={(e) => setValue(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="care-unit">Unitate</Label>
                <select id="care-unit" className="h-9 w-full rounded-md border bg-background px-2 text-sm"
                  value={unit} onChange={(e) => setUnit(e.target.value)}>
                  <option>V</option><option>%</option>
                </select>
              </div>
            </div>
          ) : (
            <div className="space-y-1.5">
              <Label htmlFor="care-due">Data și ora</Label>
              <Input id="care-due" type="datetime-local" value={dueAt} onChange={(e) => setDueAt(e.target.value)} />
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={save.isPending}>Anulează</Button>
          <Button onClick={() => save.mutate()} disabled={!valid || save.isPending}>Salvează</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function PozeDauneTab({ photos, damages, canWrite, vehicleId, onChanged }: {
  photos: LogisticsPhoto[]; damages: LogisticsDamage[]; canWrite: boolean; vehicleId: number; onChanged: () => void
}) {
  const [photoOpen, setPhotoOpen] = useState(false)
  const [damageOpen, setDamageOpen] = useState(false)
  const delPhoto = useMutation({
    mutationFn: (id: number) => logisticsApi.deletePhoto(id),
    onSuccess: () => { toast.success('Poză ștearsă.'); onChanged() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  const delDamage = useMutation({
    mutationFn: (id: number) => logisticsApi.deleteDamage(id),
    onSuccess: () => { toast.success('Daună ștearsă.'); onChanged() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  const setCover = useMutation({
    mutationFn: (id: number) => logisticsApi.setCoverPhoto(id),
    onSuccess: () => { toast.success('Copertă setată.'); onChanged() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  // lightbox: any thumbnail opens a zoomable popup (click the image to magnify)
  const [zoom, setZoom] = useState<{ src: string; caption: string | null } | null>(null)
  const [zoomed, setZoomed] = useState(false)
  const openZoom = (src: string, caption: string | null) => { setZoomed(false); setZoom({ src, caption }) }
  // damage photos live on the Daune records but belong in the Poze gallery too
  const damagePhotos = damages.filter((d) => safeHref(d.photo_url))

  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <SectionCard title="Poze" action={canWrite && (
        <Button size="sm" variant="outline" onClick={() => setPhotoOpen(true)}><Plus className="h-4 w-4" /> Adaugă poză</Button>
      )}>
        {photos.length === 0 && damagePhotos.length === 0
          ? <p className="py-1.5 text-sm text-muted-foreground">Fără poze.</p>
          : (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {photos.map((p) => {
                const src = safeHref(p.url)
                return (
                  <div key={`p${p.id}`} className="group relative overflow-hidden rounded-lg border">
                    {src
                      ? <img src={src} alt={p.caption || 'Poză'} onClick={() => openZoom(src, p.caption)}
                          className="aspect-square w-full cursor-zoom-in object-cover" />
                      : <div className="grid aspect-square w-full place-items-center bg-muted text-xs text-muted-foreground">fără imagine</div>}
                    {p.caption && <p className="truncate px-1.5 py-1 text-xs">{p.caption}</p>}
                    {p.is_cover ? (
                      <span className="absolute left-1 top-1 inline-flex items-center gap-1 rounded-md bg-amber-500/90 px-1.5 py-0.5 text-[11px] font-medium text-white">
                        <Star className="h-3 w-3 fill-current" /> Copertă
                      </span>
                    ) : canWrite && src && (
                      <Button size="icon" variant="secondary" title="Setează drept copertă"
                        className="absolute left-1 top-1 h-6 w-6 opacity-0 transition-opacity group-hover:opacity-100"
                        onClick={() => setCover.mutate(p.id)} aria-label="Setează drept copertă">
                        <Star className="h-3.5 w-3.5" />
                      </Button>
                    )}
                    {canWrite && (
                      <Button size="icon" variant="secondary"
                        className="absolute right-1 top-1 h-6 w-6 opacity-0 transition-opacity group-hover:opacity-100"
                        onClick={() => delPhoto.mutate(p.id)} aria-label="Șterge poză">
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    )}
                  </div>
                )
              })}
              {damagePhotos.map((d) => {
                const src = safeHref(d.photo_url)!
                return (
                  <div key={`d${d.id}`} className="group relative overflow-hidden rounded-lg border">
                    <img src={src} alt={d.zone || 'Daună'} onClick={() => openZoom(src, d.zone || 'Daună')}
                      className="aspect-square w-full cursor-zoom-in object-cover" />
                    <p className="truncate px-1.5 py-1 text-xs">{d.zone || 'Daună'}</p>
                    <span className="absolute left-1 top-1 inline-flex items-center gap-1 rounded-md bg-amber-500/90 px-1.5 py-0.5 text-[11px] font-medium text-white">
                      <TriangleAlert className="h-3 w-3" /> Daună
                    </span>
                  </div>
                )
              })}
            </div>
          )}
        {photoOpen && <AddPhotoDialog vehicleId={vehicleId} onClose={() => setPhotoOpen(false)} onDone={onChanged} />}
      </SectionCard>

      <SectionCard title="Daune" action={canWrite && (
        <Button size="sm" variant="outline" onClick={() => setDamageOpen(true)}><Plus className="h-4 w-4" /> Adaugă daună</Button>
      )}>
        {damages.length === 0
          ? <p className="py-1.5 text-sm text-muted-foreground">Fără daune înregistrate.</p>
          : damages.map((d) => (
            <div key={d.id} className="flex flex-wrap items-center gap-2 border-b border-border/50 py-1 text-sm last:border-b-0">
              <TriangleAlert className="h-4 w-4 shrink-0 text-amber-500" />
              <span className="font-medium">{d.zone || 'Daună'}</span>
              {d.description && <span className="text-muted-foreground">{d.description}</span>}
              {d.severity && <Badge variant={d.severity === 'mare' ? 'destructive' : 'secondary'}>{d.severity}</Badge>}
              {safeHref(d.photo_url) && (
                <button type="button" onClick={() => openZoom(safeHref(d.photo_url)!, d.zone || 'Daună')}
                  className="text-primary hover:underline">poză</button>
              )}
              {canWrite && (
                <Button size="icon" variant="ghost" className="ml-auto h-7 w-7 text-muted-foreground"
                  onClick={() => delDamage.mutate(d.id)} aria-label="Șterge daună">
                  <Trash2 className="h-4 w-4" />
                </Button>
              )}
            </div>
          ))}
        {damageOpen && <AddDamageDialog vehicleId={vehicleId} onClose={() => setDamageOpen(false)} onDone={onChanged} />}
      </SectionCard>

      {zoom && (
        <Dialog open onOpenChange={(o) => !o && setZoom(null)}>
          <DialogContent className="max-w-4xl">
            <DialogHeader><DialogTitle>{zoom.caption || 'Poză'}</DialogTitle></DialogHeader>
            <div className="max-h-[75vh] overflow-auto rounded-lg bg-muted/30">
              <img
                src={zoom.src} alt={zoom.caption || 'Poză'}
                onClick={() => setZoomed((z) => !z)}
                className={zoomed
                  ? 'max-w-none cursor-zoom-out'
                  : 'mx-auto max-h-[75vh] w-full cursor-zoom-in object-contain'}
              />
            </div>
            <p className="text-center text-xs text-muted-foreground">Click pe imagine pentru zoom</p>
          </DialogContent>
        </Dialog>
      )}
    </div>
  )
}

function AddPhotoDialog({ vehicleId, onClose, onDone }: { vehicleId: number; onClose: () => void; onDone: () => void }) {
  const [caption, setCaption] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const upload = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      if (caption.trim()) fd.append('caption', caption.trim())
      if (file) fd.append('file', file)
      return logisticsApi.uploadPhoto(vehicleId, fd)
    },
    onSuccess: () => { toast.success('Poză adăugată.'); onDone(); onClose() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Adaugă poză</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="photo-file">Fișier</Label>
            <Input id="photo-file" type="file" accept="image/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} autoFocus />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="photo-caption">Descriere</Label>
            <Input id="photo-caption" value={caption} onChange={(e) => setCaption(e.target.value)} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={upload.isPending}>Anulează</Button>
          <Button onClick={() => upload.mutate()} disabled={file == null || upload.isPending}>Încarcă</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function AddDamageDialog({ vehicleId, onClose, onDone }: { vehicleId: number; onClose: () => void; onDone: () => void }) {
  const [zone, setZone] = useState('')
  const [description, setDescription] = useState('')
  const [severity, setSeverity] = useState('ușoară')
  const [file, setFile] = useState<File | null>(null)
  const save = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('zone', zone.trim())
      if (description.trim()) fd.append('description', description.trim())
      fd.append('severity', severity)
      if (file) fd.append('file', file)
      return logisticsApi.addDamage(vehicleId, fd)
    },
    onSuccess: () => { toast.success('Daună adăugată.'); onDone(); onClose() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Adaugă daună</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="damage-zone">Zonă / parte</Label>
            <Input id="damage-zone" value={zone} placeholder="ex. Bara față" onChange={(e) => setZone(e.target.value)} autoFocus />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="damage-desc">Descriere</Label>
            <Input id="damage-desc" value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="damage-sev">Gravitate</Label>
            <select id="damage-sev" className="h-9 w-full rounded-md border bg-background px-2 text-sm"
              value={severity} onChange={(e) => setSeverity(e.target.value)}>
              <option>ușoară</option><option>medie</option><option>mare</option>
            </select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="damage-file">Poză (opțional)</Label>
            <Input id="damage-file" type="file" accept="image/*" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={save.isPending}>Anulează</Button>
          <Button onClick={() => save.mutate()} disabled={!zone.trim() || save.isPending}>Salvează</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function IstoricTab({ history }: { history: FisaHistoryRow[] }) {
  if (!history.length) return <EmptyState title="Fără istoric" description="Nu există evenimente înregistrate." />
  return (
    <Card className="divide-y border-border/60 shadow-none">
      {history.map((row) => {
        const diff = formatHistoryDiff(row.old_value, row.new_value)
        return (
          <div key={row.id} className="flex flex-wrap items-baseline gap-x-2 px-4 py-1.5 text-sm">
            <span className="font-medium">{historyEventLabel(row.event_type)}</span>
            {diff && <span className="text-muted-foreground">{diff}</span>}
            {row.actor && <span className="text-muted-foreground/70">· {row.actor}</span>}
            <span className="ml-auto tabular-nums text-muted-foreground/70">{fmtDate(row.created_at)}</span>
          </div>
        )
      })}
    </Card>
  )
}
