import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { CalendarDays, ChevronLeft, ChevronRight, Plus } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState } from '@/components/shared/EmptyState'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import {
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
} from '@/components/ui/select'
import { cn } from '@/lib/utils'
import { logisticsApi, type CalendarAppointment } from '@/api/logistics'
import { useLogisticsCompanyScope } from '@/stores/logisticsStore'
import TimeGrid from '@/pages/Hub/TimeGrid'
import { extractErrorMessage } from './Parc.helpers'
import {
  toDateParam,
  type CalView,
  viewRange,
  dayColsFor,
  shiftAnchor,
  rangeLabel,
  appointmentToEvent,
  monthGridWeeks,
  typeColor,
  distinctResources,
  filterAppointmentsByResource,
  NEW_APPOINTMENT_TYPES,
  EMPTY_NEW_APPOINTMENT_FORM,
  isNewAppointmentFormValid,
  buildCreateTaskPayload,
  type NewAppointmentFormState,
  type NewAppointmentType,
} from './Calendar.helpers'

const VIEW_OPTIONS: readonly [CalView, string][] = [['day', 'Zi'], ['week', 'Săptămână'], ['month', 'Lună']]
const MONTH_DOW = ['Lun', 'Mar', 'Mie', 'Joi', 'Vin', 'Sâm', 'Dum']
const MAX_CHIPS = 4

function MonthCell({ date, anchorMonth, appointments }: {
  date: Date
  anchorMonth: number
  appointments: CalendarAppointment[]
}) {
  const isToday = toDateParam(date) === toDateParam(new Date())
  const inMonth = date.getMonth() === anchorMonth
  return (
    <div className={cn(
      'min-h-20 border border-border/60 p-1 text-xs',
      !inMonth && 'bg-muted/30 text-muted-foreground',
      isToday && 'border-primary/60 bg-primary/5',
    )}>
      <div className="mb-0.5 font-medium tabular-nums">{date.getDate()}</div>
      <div className="space-y-0.5">
        {appointments.slice(0, MAX_CHIPS).map((appt) => (
          <div key={appt.id} className={cn('truncate rounded px-1', typeColor(appt.type))} title={appt.title}>
            {appt.title}
          </div>
        ))}
        {appointments.length > MAX_CHIPS && (
          <div className="text-muted-foreground">+{appointments.length - MAX_CHIPS}</div>
        )}
      </div>
    </div>
  )
}

function MonthGrid({ anchor, byDay }: { anchor: Date; byDay: Map<string, CalendarAppointment[]> }) {
  const cells = useMemo(() => monthGridWeeks(anchor).flat(), [anchor])
  return (
    <div className="overflow-hidden rounded-lg border">
      <div className="grid grid-cols-7 border-b bg-muted/40 text-center text-xs font-medium text-muted-foreground">
        {MONTH_DOW.map((d) => <div key={d} className="py-1.5">{d}</div>)}
      </div>
      <div className="grid grid-cols-7">
        {cells.map((date) => (
          <MonthCell
            key={toDateParam(date)}
            date={date}
            anchorMonth={anchor.getMonth()}
            appointments={byDay.get(toDateParam(date)) ?? []}
          />
        ))}
      </div>
    </div>
  )
}

function NewAppointmentDialog({
  open,
  form,
  isPending,
  vehicleOptions,
  onFieldChange,
  onCancel,
  onConfirm,
}: {
  open: boolean
  form: NewAppointmentFormState
  isPending: boolean
  vehicleOptions: { id: number; label: string }[]
  onFieldChange: (patch: Partial<NewAppointmentFormState>) => void
  onCancel: () => void
  onConfirm: () => void
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onCancel() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Programare nouă</DialogTitle>
        </DialogHeader>

        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="new-appt-vehicle">Vehicul</Label>
            <Select value={form.vehicleId} onValueChange={(v) => onFieldChange({ vehicleId: v })}>
              <SelectTrigger id="new-appt-vehicle">
                <SelectValue placeholder="Selectează vehiculul" />
              </SelectTrigger>
              <SelectContent>
                {vehicleOptions.map((v) => (
                  <SelectItem key={v.id} value={String(v.id)}>{v.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="new-appt-action">Acțiune</Label>
            <Input
              id="new-appt-action"
              value={form.action}
              onChange={(e) => onFieldChange({ action: e.target.value })}
              placeholder="ex. Programare RAR"
              autoFocus
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="new-appt-type">Tip</Label>
              <Select value={form.type} onValueChange={(v) => onFieldChange({ type: v as NewAppointmentType })}>
                <SelectTrigger id="new-appt-type">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {NEW_APPOINTMENT_TYPES.map((type) => (
                    <SelectItem key={type} value={type}>{type}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="new-appt-assignee">Responsabil</Label>
              <Input
                id="new-appt-assignee"
                value={form.assignee}
                onChange={(e) => onFieldChange({ assignee: e.target.value })}
                placeholder="ex. Logistică"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="new-appt-due">Data și ora</Label>
            <Input
              id="new-appt-due"
              type="datetime-local"
              value={form.dueAt}
              onChange={(e) => onFieldChange({ dueAt: e.target.value })}
            />
          </div>
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onCancel} disabled={isPending}>
            Anulează
          </Button>
          <Button
            type="button"
            onClick={onConfirm}
            disabled={!isNewAppointmentFormValid(form) || isPending}
          >
            Creează
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** The Calendar tab of the unified Parc workspace (ParcWorkspace.tsx owns the
 * page title + tab bar; this renders only the `calendar` tab's content). A
 * Zi/Săptămână/Lună calendar backed by `GET /api/logistics/calendar?from&to`
 * (jarvis/logistics/routes/calendar.py). Day/week reuse the shared Hub
 * `TimeGrid` (appointments are task `due_at` deadlines → short blocks, untimed
 * ones in the all-day band); month renders a lightweight day-cell grid.
 * View + anchor are local state (the view persists in localStorage); the
 * resource filter and "Programare nouă" dialog carry over from the old agenda.
 */
export function ParcCalendar() {
  const queryClient = useQueryClient()
  const [view, setView] = useState<CalView>(() => {
    const saved = typeof localStorage !== 'undefined' ? localStorage.getItem('logistics-cal-view') : null
    return saved === 'day' || saved === 'week' || saved === 'month' ? saved : 'week'
  })
  const [anchor, setAnchor] = useState(() => new Date())
  const [resourceFilter, setResourceFilter] = useState('')

  function changeView(next: CalView) {
    setView(next)
    try { localStorage.setItem('logistics-cal-view', next) } catch { /* ignore */ }
  }

  const { from, to } = useMemo(() => viewRange(view, anchor), [view, anchor])
  const dayCols = useMemo(() => dayColsFor(view, anchor), [view, anchor])

  const scope = useLogisticsCompanyScope()

  const { data, isPending, error } = useQuery({
    queryKey: ['logistics', 'calendar', scope, from, to],
    queryFn: () => logisticsApi.getCalendar({ from, to }, scope),
  })

  const appointments = data?.appointments ?? []
  const resourceOptions = useMemo(() => distinctResources(appointments), [appointments])
  const visibleAppointments = useMemo(
    () => filterAppointmentsByResource(appointments, resourceFilter),
    [appointments, resourceFilter],
  )
  const events = useMemo(() => visibleAppointments.map(appointmentToEvent), [visibleAppointments])
  const byDay = useMemo(() => {
    const map = new Map<string, CalendarAppointment[]>()
    for (const appt of visibleAppointments) {
      const list = map.get(appt.day) ?? []
      list.push(appt)
      map.set(appt.day, list)
    }
    return map
  }, [visibleAppointments])

  function goPrev() { setAnchor((a) => shiftAnchor(view, a, -1)) }
  function goNext() { setAnchor((a) => shiftAnchor(view, a, 1)) }
  function goToday() { setAnchor(new Date()) }

  // ── "Programare nouă" create dialog ─────────────────────────────────────
  const [dialogOpen, setDialogOpen] = useState(false)
  const [form, setForm] = useState<NewAppointmentFormState>(EMPTY_NEW_APPOINTMENT_FORM)

  // Vehicle options for the dialog's picker -- fetched only while the dialog
  // is open. Deliberately NOT scoped by the tenant switcher: creating a task
  // is an own-company WRITE (backend 403s another tenant's vehicle), so the
  // picker offers only the caller's own-company vehicles.
  const { data: vehiclesData } = useQuery({
    queryKey: ['logistics', 'vehicles', 'all-for-new-appointment'],
    queryFn: () => logisticsApi.listVehicles(),
    enabled: dialogOpen,
  })
  const vehicleOptions = useMemo(
    () => (vehiclesData?.vehicles ?? []).map((v) => ({
      id: v.id,
      label: v.vehicul ? `${v.vehicul} · ${v.comanda}` : v.comanda,
    })),
    [vehiclesData],
  )

  const createMutation = useMutation({
    mutationFn: () => logisticsApi.createTask(buildCreateTaskPayload(form)),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['logistics', 'calendar'] })
      toast.success('Programarea a fost creată.')
      setDialogOpen(false)
      setForm(EMPTY_NEW_APPOINTMENT_FORM)
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err))
    },
  })

  function openDialog(prefillDueAt?: string) {
    setForm({ ...EMPTY_NEW_APPOINTMENT_FORM, dueAt: prefillDueAt ?? '' })
    setDialogOpen(true)
  }
  function closeDialog() { setDialogOpen(false) }
  function handleFieldChange(patch: Partial<NewAppointmentFormState>) {
    setForm((prev) => ({ ...prev, ...patch }))
  }
  function handleConfirm() {
    if (!isNewAppointmentFormValid(form)) return
    createMutation.mutate()
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Calendar</h2>
          <p className="text-sm text-muted-foreground">Rezervări, deplasări și disponibilitate</p>
        </div>
        <Button type="button" onClick={() => openDialog()}>
          <Plus className="h-4 w-4" />
          Programare nouă
        </Button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          <Button type="button" variant="outline" size="icon" onClick={goPrev} aria-label="Perioada precedentă">
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <Button type="button" variant="outline" onClick={goToday}>Azi</Button>
          <Button type="button" variant="outline" size="icon" onClick={goNext} aria-label="Perioada următoare">
            <ChevronRight className="h-4 w-4" />
          </Button>
          <span className="ml-2 text-sm font-medium capitalize text-muted-foreground">
            {rangeLabel(view, anchor)}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-0.5 rounded-lg bg-muted p-0.5">
            {VIEW_OPTIONS.map(([v, label]) => (
              <button
                key={v}
                type="button"
                onClick={() => changeView(v)}
                className={cn(
                  'rounded-md px-3 py-1 text-sm font-medium transition-colors',
                  view === v ? 'bg-background text-foreground shadow-sm' : 'text-muted-foreground',
                )}
              >
                {label}
              </button>
            ))}
          </div>

          <Select value={resourceFilter || 'all'} onValueChange={(v) => setResourceFilter(v === 'all' ? '' : v)}>
            <SelectTrigger className="w-full sm:w-52" aria-label="Resursă">
              <SelectValue placeholder="Toate resursele" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">Toate resursele</SelectItem>
              {resourceOptions.map((r) => <SelectItem key={r} value={r}>{r}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
      </div>

      {error ? (
        <EmptyState
          icon={<CalendarDays className="h-8 w-8" />}
          title="Eroare la încărcare"
          description={extractErrorMessage(error)}
        />
      ) : isPending ? (
        <Skeleton className="h-96 w-full rounded-lg" />
      ) : view === 'month' ? (
        <MonthGrid anchor={anchor} byDay={byDay} />
      ) : (
        <TimeGrid
          dayCols={dayCols}
          events={events}
          onEventClick={() => { /* read-only: deadlines open nothing this phase */ }}
          onSlotAdd={(departure) => openDialog(departure)}
          pxPerHour={view === 'day' ? 112 : undefined}
        />
      )}

      <NewAppointmentDialog
        open={dialogOpen}
        form={form}
        isPending={createMutation.isPending}
        vehicleOptions={vehicleOptions}
        onFieldChange={handleFieldChange}
        onCancel={closeDialog}
        onConfirm={handleConfirm}
      />
    </div>
  )
}
