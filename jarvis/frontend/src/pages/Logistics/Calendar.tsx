import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { CalendarDays, ChevronLeft, ChevronRight, Plus } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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
import { logisticsApi, type CalendarAppointment } from '@/api/logistics'
import { useLogisticsCompanyScope } from '@/stores/logisticsStore'
import { formatDueTime } from './Kanban.helpers'
import { extractErrorMessage } from './Parc.helpers'
import {
  mondayOf,
  weekDates,
  addWeeks,
  toDateParam,
  formatDayHeading,
  formatWeekRangeLabel,
  groupAppointmentsByDay,
  distinctResources,
  filterAppointmentsByResource,
  NEW_APPOINTMENT_TYPES,
  EMPTY_NEW_APPOINTMENT_FORM,
  isNewAppointmentFormValid,
  buildCreateTaskPayload,
  type NewAppointmentFormState,
  type NewAppointmentType,
} from './Calendar.helpers'

function AppointmentRow({ appt }: { appt: CalendarAppointment }) {
  return (
    <div className="flex items-center gap-3 border-b py-2 text-sm last:border-b-0">
      <span className="w-12 shrink-0 tabular-nums text-muted-foreground">{formatDueTime(appt.time)}</span>
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{appt.title}</p>
        <p className="truncate text-xs text-muted-foreground">
          {appt.resource}
          {appt.vehicle_model && (
            <>
              <span className="text-muted-foreground/60"> · </span>
              {appt.vehicle_model}
            </>
          )}
        </p>
      </div>
    </div>
  )
}

function DayCard({ date, appointments }: { date: Date; appointments: CalendarAppointment[] }) {
  const isToday = toDateParam(date) === toDateParam(new Date())
  return (
    <Card className={isToday ? 'border-primary/50' : undefined}>
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center justify-between text-sm font-medium capitalize">
          <span>{formatDayHeading(date)}</span>
          {isToday && <span className="text-xs font-normal text-primary">Azi</span>}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {appointments.length === 0 ? (
          <p className="py-2 text-sm text-muted-foreground">Fără programări</p>
        ) : (
          appointments.map((appt) => <AppointmentRow key={appt.id} appt={appt} />)
        )}
      </CardContent>
    </Card>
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

/** The Calendar tab of the unified Parc workspace (ParcWorkspace.tsx owns
 * the page-level title + the Azi/Status/Parc/Calendar/Setări tab bar; this
 * renders only the `calendar` tab's own content). A week-view agenda backed
 * by `GET /api/logistics/calendar?from&to` (see jarvis/logistics/routes/
 * calendar.py) -- appointments are tasks with a scheduled `due_at`, each
 * shown as time · title · resource under its own day. Week navigation and
 * the resource filter are local component state, not URL params (same
 * choice Kanban.tsx's filters made -- ParcWorkspace's `?tab=` is the only
 * bit of state that lives in the querystring). */
export function ParcCalendar() {
  const queryClient = useQueryClient()
  const [weekStart, setWeekStart] = useState(() => mondayOf(new Date()))
  const [resourceFilter, setResourceFilter] = useState('')

  const week = useMemo(() => weekDates(weekStart), [weekStart])
  const from = toDateParam(week[0])
  const to = toDateParam(week[6])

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
  const grouped = useMemo(() => groupAppointmentsByDay(visibleAppointments, week), [visibleAppointments, week])

  function goToPrevWeek() {
    setWeekStart((prev) => addWeeks(prev, -1))
  }
  function goToNextWeek() {
    setWeekStart((prev) => addWeeks(prev, 1))
  }
  function goToToday() {
    setWeekStart(mondayOf(new Date()))
  }

  // ── "Programare nouă" create dialog ─────────────────────────────────────
  const [dialogOpen, setDialogOpen] = useState(false)
  const [form, setForm] = useState<NewAppointmentFormState>(EMPTY_NEW_APPOINTMENT_FORM)

  // Vehicle options for the dialog's picker -- only fetched once the dialog
  // is actually open, so the Calendar tab's normal load doesn't pay for a
  // second request it usually doesn't need. Deliberately NOT scoped by the
  // tenant switcher: creating a task is an own-company WRITE (the backend
  // 403s a vehicle from another tenant), so the picker must only offer the
  // caller's own-company vehicles regardless of the "Toate Companiile" view.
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

  function openDialog() {
    setForm(EMPTY_NEW_APPOINTMENT_FORM)
    setDialogOpen(true)
  }
  function closeDialog() {
    setDialogOpen(false)
  }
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
        <Button type="button" onClick={openDialog}>
          <Plus className="h-4 w-4" />
          Programare nouă
        </Button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          <Button type="button" variant="outline" size="icon" onClick={goToPrevWeek} aria-label="Săptămâna precedentă">
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <Button type="button" variant="outline" onClick={goToToday}>Azi</Button>
          <Button type="button" variant="outline" size="icon" onClick={goToNextWeek} aria-label="Săptămâna următoare">
            <ChevronRight className="h-4 w-4" />
          </Button>
          <span className="ml-2 text-sm font-medium capitalize text-muted-foreground">
            {formatWeekRangeLabel(weekStart)}
          </span>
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

      {error ? (
        <EmptyState
          icon={<CalendarDays className="h-8 w-8" />}
          title="Eroare la încărcare"
          description={extractErrorMessage(error)}
        />
      ) : isPending ? (
        <div className="space-y-2">
          {week.map((date) => <Skeleton key={toDateParam(date)} className="h-24 w-full rounded-lg" />)}
        </div>
      ) : (
        <div className="space-y-3">
          {week.map((date) => (
            <DayCard key={toDateParam(date)} date={date} appointments={grouped[toDateParam(date)] ?? []} />
          ))}
        </div>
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
