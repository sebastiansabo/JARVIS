import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Plus, Check, RotateCw, Wrench, ListChecks } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { logisticsApi, type FisaTask, type FisaChecklist } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'
import { SectionCard, TaskLine, fmtDate } from './VehicleDetail'
import { cadenceLabel, cadencePreset } from './ActivitatiTab.helpers'

// Activități — the car's task hub (replaces the old Pregătire + Îngrijire tabs):
// a per-car destination checklist (warning-only stage gate), one-time tasks, and
// recurring tasks whose completion auto-rolls the next occurrence.
type Props = {
  tasks: FisaTask[]
  checklist: FisaChecklist | null
  checklistDone: string[]
  checklistTotal: number
  checklistRemaining: number
  canWrite: boolean
  vehicleId: number
  onChanged: () => void
}

function itemLabel(i: unknown): string {
  return typeof i === 'string' ? i : ((i as { label?: string })?.label ?? '')
}

export default function ActivitatiTab({
  tasks, checklist, checklistDone, checklistTotal, checklistRemaining,
  canWrite, vehicleId, onChanged,
}: Props) {
  const [addKind, setAddKind] = useState<'once' | 'recurring' | null>(null)
  const [completing, setCompleting] = useState<FisaTask | null>(null)

  const items = (checklist?.items ?? []).map(itemLabel).filter(Boolean)
  const doneSet = new Set(checklistDone)
  const unice = tasks.filter((t) => !t.recurrence_days && t.status !== 'Finalizat')
  const recurente = tasks.filter((t) => t.recurrence_days && t.status !== 'Finalizat')

  const toggle = useMutation({
    mutationFn: ({ label, done }: { label: string; done: boolean }) =>
      logisticsApi.setChecklistItem(vehicleId, label, done),
    onSuccess: onChanged,
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <SectionCard
        title={`Checklist${checklist?.destinatie ? ` · ${checklist.destinatie}` : ''}`}
        icon={<ListChecks className="h-3.5 w-3.5" />} tint="blue"
        action={checklistTotal > 0 && (
          <Badge variant="outline" className={`border-transparent ${checklistRemaining > 0
            ? 'bg-amber-500/15 text-amber-700 dark:text-amber-500'
            : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-400'}`}>
            {checklistTotal - checklistRemaining}/{checklistTotal}{checklistRemaining > 0 ? ' · incomplet' : ''}
          </Badge>
        )}
      >
        {items.length === 0
          ? <p className="py-1.5 text-sm text-muted-foreground">Fără checklist pentru această destinație.</p>
          : items.map((label) => {
            const done = doneSet.has(label)
            return (
              <button
                key={label} type="button" disabled={!canWrite || toggle.isPending}
                onClick={() => toggle.mutate({ label, done: !done })}
                className="flex w-full items-center gap-2 border-b border-border/40 py-1.5 text-left text-sm leading-tight last:border-b-0 disabled:cursor-default"
              >
                <span className={`grid h-4 w-4 shrink-0 place-items-center rounded border ${done
                  ? 'border-emerald-500 bg-emerald-500 text-white' : 'border-muted-foreground/40'}`}>
                  {done && <Check className="h-3 w-3" />}
                </span>
                <span className={done ? 'text-muted-foreground line-through' : ''}>{label}</span>
              </button>
            )
          })}
      </SectionCard>

      <SectionCard
        title="Task-uri unice" icon={<Wrench className="h-3.5 w-3.5" />} tint="amber"
        action={canWrite && (
          <Button size="sm" variant="outline" onClick={() => setAddKind('once')}>
            <Plus className="h-4 w-4" /> Adaugă task
          </Button>
        )}
      >
        {unice.length === 0
          ? <p className="py-1.5 text-sm text-muted-foreground">Fără task-uri.</p>
          : unice.map((t) => <TaskLine key={t.id} task={t} />)}
      </SectionCard>

      <SectionCard
        title="Recurente" icon={<RotateCw className="h-3.5 w-3.5" />} tint="teal"
        action={canWrite && (
          <Button size="sm" variant="outline" onClick={() => setAddKind('recurring')}>
            <Plus className="h-4 w-4" /> Adaugă recurent
          </Button>
        )}
      >
        {recurente.length === 0
          ? <p className="py-1.5 text-sm text-muted-foreground">Fără task-uri recurente.</p>
          : recurente.map((t) => (
            <RecurrentLine key={t.id} task={t} canWrite={canWrite} onComplete={() => setCompleting(t)} />
          ))}
      </SectionCard>

      {addKind && (
        <AddTaskDialog
          vehicleId={vehicleId} recurring={addKind === 'recurring'}
          onClose={() => setAddKind(null)} onDone={onChanged}
        />
      )}
      {completing && (
        <CompleteDialog task={completing} onClose={() => setCompleting(null)} onDone={onChanged} />
      )}
    </div>
  )
}

function RecurrentLine({ task, canWrite, onComplete }: {
  task: FisaTask; canWrite: boolean; onComplete: () => void
}) {
  const m = task.measured_result as { value?: unknown; unit?: unknown } | null | undefined
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-border/40 py-1.5 text-sm leading-tight last:border-b-0">
      <span className="font-medium">{task.action || task.type}</span>
      <Badge variant="secondary" className="font-normal">{cadenceLabel(task.recurrence_days)}</Badge>
      <span className="text-xs text-muted-foreground">urm: {fmtDate(task.due_at)}</span>
      {m?.value != null && (
        <span className="text-xs tabular-nums text-muted-foreground">
          {String(m.value)}{m.unit ? ` ${m.unit}` : ''}
        </span>
      )}
      {canWrite && (
        <Button size="sm" variant="ghost" className="ml-auto h-7 text-muted-foreground" onClick={onComplete}>
          <Check className="h-3.5 w-3.5" /> Efectuat
        </Button>
      )}
    </div>
  )
}

const ONE_TIME_TYPES = ['Recepție', 'Documente', 'Pregătire', 'Altul']

function AddTaskDialog({ vehicleId, recurring, onClose, onDone }: {
  vehicleId: number; recurring: boolean; onClose: () => void; onDone: () => void
}) {
  const [action, setAction] = useState('')
  const [type, setType] = useState('Pregătire')
  const [assignee, setAssignee] = useState('')
  const [dueAt, setDueAt] = useState('')
  const [days, setDays] = useState(30)

  const create = useMutation({
    mutationFn: () => logisticsApi.createTask({
      vehicle_id: vehicleId,
      action: action.trim(),
      type: recurring ? 'Îngrijire' : type,
      ...(assignee.trim() ? { assignee: assignee.trim() } : {}),
      ...(recurring ? { recurrence_days: days } : (dueAt ? { due_at: dueAt } : {})),
    }),
    onSuccess: () => { toast.success(recurring ? 'Task recurent adăugat.' : 'Task adăugat.'); onDone(); onClose() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{recurring ? 'Adaugă task recurent' : 'Adaugă task'}</DialogTitle>
        </DialogHeader>
        <div className="space-y-3">
          <div>
            <Label htmlFor="act-action">Descriere</Label>
            <Input id="act-action" value={action} onChange={(e) => setAction(e.target.value)}
              placeholder={recurring ? 'ex. Verificare baterie' : 'ex. Spălare + PDI'} />
          </div>
          {!recurring && (
            <div>
              <Label htmlFor="act-type">Tip</Label>
              <select id="act-type" value={type} onChange={(e) => setType(e.target.value)}
                className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 text-sm">
                {ONE_TIME_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
              </select>
            </div>
          )}
          <div>
            <Label htmlFor="act-assignee">Responsabil (opțional)</Label>
            <Input id="act-assignee" value={assignee} onChange={(e) => setAssignee(e.target.value)} />
          </div>
          {recurring ? (
            <div>
              <Label htmlFor="act-days">Repetă la fiecare (zile)</Label>
              <Input id="act-days" type="number" min={1} value={days}
                onChange={(e) => setDays(Math.max(1, Number(e.target.value) || 1))} />
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {cadencePreset.map((p) => (
                  <button key={p.days} type="button" onClick={() => setDays(p.days)}
                    className={`rounded-md border px-2 py-0.5 text-xs transition ${days === p.days
                      ? 'border-transparent bg-muted text-foreground' : 'text-muted-foreground hover:text-foreground'}`}>
                    {p.label}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div>
              <Label htmlFor="act-due">Scadență (opțional)</Label>
              <Input id="act-due" type="datetime-local" value={dueAt} onChange={(e) => setDueAt(e.target.value)} />
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Anulează</Button>
          <Button disabled={!action.trim() || create.isPending} onClick={() => create.mutate()}>Salvează</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function CompleteDialog({ task, onClose, onDone }: {
  task: FisaTask; onClose: () => void; onDone: () => void
}) {
  const [value, setValue] = useState('')
  const [unit, setUnit] = useState('')

  const complete = useMutation({
    mutationFn: () => logisticsApi.completeTask(
      task.id,
      value.trim() ? { measured_result: { value: Number(value), unit: unit.trim() || null } } : undefined,
    ),
    onSuccess: () => { toast.success('Efectuat — următoarea programare a fost creată.'); onDone(); onClose() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Efectuat: {task.action || task.type}</DialogTitle>
        </DialogHeader>
        <p className="text-sm text-muted-foreground">
          Marchează ca efectuat; următoarea apariție ({cadenceLabel(task.recurrence_days)}) se creează automat.
        </p>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <Label htmlFor="cmp-val">Valoare măsurată (opțional)</Label>
            <Input id="cmp-val" type="number" value={value} onChange={(e) => setValue(e.target.value)} />
          </div>
          <div>
            <Label htmlFor="cmp-unit">Unitate</Label>
            <Input id="cmp-unit" value={unit} onChange={(e) => setUnit(e.target.value)} placeholder="ex. V, bar" />
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Anulează</Button>
          <Button disabled={complete.isPending} onClick={() => complete.mutate()}>Confirmă</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
