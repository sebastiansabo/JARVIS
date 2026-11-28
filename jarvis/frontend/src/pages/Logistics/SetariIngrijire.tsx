import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { HeartPulse, Pencil, Plus, Trash2 } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { EmptyState } from '@/components/shared/EmptyState'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { logisticsApi, type CareProgram } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'
import { approvalStateBadgeVariant, formatCareProgramSummary, isCareProgramFormValid } from './Setari.helpers'

const CARE_PROGRAMS_QUERY_KEY = ['logistics', 'care-programs']

interface CareProgramFormState {
  name: string
  interval_days: string
  unit: string
  requires_measured_result: boolean
}

const EMPTY_CARE_FORM: CareProgramFormState = {
  name: '', interval_days: '', unit: '', requires_measured_result: true,
}

function programToForm(program: CareProgram): CareProgramFormState {
  return {
    name: program.name,
    interval_days: program.interval_days != null ? String(program.interval_days) : '',
    unit: program.unit ?? '',
    requires_measured_result: program.requires_measured_result,
  }
}

function CareProgramDialog({
  open, isEditing, form, isPending, onFieldChange, onCancel, onConfirm,
}: {
  open: boolean
  isEditing: boolean
  form: CareProgramFormState
  isPending: boolean
  onFieldChange: (patch: Partial<CareProgramFormState>) => void
  onCancel: () => void
  onConfirm: () => void
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onCancel() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{isEditing ? 'Editează programul' : 'Program nou'}</DialogTitle>
        </DialogHeader>

        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="care-name">Nume</Label>
            <Input
              id="care-name"
              value={form.name}
              onChange={(e) => onFieldChange({ name: e.target.value })}
              placeholder="ex. Verificare baterie 12 V"
              autoFocus
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="care-interval">Interval (zile)</Label>
              <Input
                id="care-interval"
                type="number"
                min={0}
                value={form.interval_days}
                onChange={(e) => onFieldChange({ interval_days: e.target.value })}
                placeholder="14"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="care-unit">Unitate</Label>
              <Input
                id="care-unit"
                value={form.unit}
                onChange={(e) => onFieldChange({ unit: e.target.value })}
                placeholder="V"
              />
            </div>
          </div>

          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="care-measured">Necesită rezultat măsurat</Label>
            <Switch
              id="care-measured"
              checked={form.requires_measured_result}
              onCheckedChange={(v) => onFieldChange({ requires_measured_result: v })}
            />
          </div>
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onCancel} disabled={isPending}>Anulează</Button>
          <Button type="button" onClick={onConfirm} disabled={!isCareProgramFormValid(form.name) || isPending}>
            Salvează
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** Setări → Îngrijire: recurring custody care routines (GET/POST /api/
 * logistics/care-programs, PUT/DELETE /api/logistics/care-programs/:id --
 * see jarvis/logistics/routes/care_programs.py). A brand-new company's
 * first GET seeds the two defaults, both pending approval, so this tab is
 * never empty on first load. */
export function SetariIngrijire() {
  const queryClient = useQueryClient()
  const { data, isPending, error } = useQuery({
    queryKey: CARE_PROGRAMS_QUERY_KEY,
    queryFn: () => logisticsApi.listCarePrograms(),
  })
  const programs = data?.care_programs ?? []

  const [dialogOpen, setDialogOpen] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [form, setForm] = useState<CareProgramFormState>(EMPTY_CARE_FORM)
  const [deleteTarget, setDeleteTarget] = useState<CareProgram | null>(null)

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: CARE_PROGRAMS_QUERY_KEY })
  }

  function formToPayload() {
    const interval = form.interval_days.trim()
    return {
      name: form.name.trim(),
      interval_days: interval ? Number(interval) : undefined,
      unit: form.unit.trim() || undefined,
      requires_measured_result: form.requires_measured_result,
    }
  }

  const createMutation = useMutation({
    mutationFn: () => logisticsApi.createCareProgram(formToPayload()),
    onSuccess: () => { invalidate(); toast.success('Programul a fost creat.'); setDialogOpen(false) },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const updateMutation = useMutation({
    mutationFn: (id: number) => logisticsApi.updateCareProgram(id, formToPayload()),
    onSuccess: () => { invalidate(); toast.success('Programul a fost actualizat.'); setDialogOpen(false) },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => logisticsApi.deleteCareProgram(id),
    onSuccess: () => { invalidate(); toast.success('Programul a fost șters.'); setDeleteTarget(null) },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  function openCreateDialog() {
    setEditingId(null)
    setForm(EMPTY_CARE_FORM)
    setDialogOpen(true)
  }
  function openEditDialog(program: CareProgram) {
    setEditingId(program.id)
    setForm(programToForm(program))
    setDialogOpen(true)
  }
  function closeDialog() {
    setDialogOpen(false)
  }
  function handleConfirm() {
    if (!isCareProgramFormValid(form.name)) return
    if (editingId != null) updateMutation.mutate(editingId)
    else createMutation.mutate()
  }

  if (error) {
    return <EmptyState icon={<HeartPulse className="h-8 w-8" />} title="Eroare la încărcare" description={extractErrorMessage(error)} />
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold tracking-tight">Programe de îngrijire în custodie</h3>
          <p className="text-sm text-muted-foreground">Rutine periodice de întreținere pentru mașinile în custodie</p>
        </div>
        <Button type="button" onClick={openCreateDialog}>
          <Plus className="h-4 w-4" />
          Program nou
        </Button>
      </div>

      {isPending ? (
        <div className="space-y-2">
          {[0, 1].map((i) => <Skeleton key={i} className="h-16 w-full rounded-lg" />)}
        </div>
      ) : programs.length === 0 ? (
        <EmptyState icon={<HeartPulse className="h-8 w-8" />} title="Niciun program" description="Nu există programe de îngrijire configurate încă." />
      ) : (
        <Card>
          <CardContent className="divide-y p-0">
            {programs.map((program) => (
              <div
                key={program.id}
                className="flex items-center justify-between gap-3 px-4 py-3 cursor-pointer hover:bg-accent/40"
                onClick={() => openEditDialog(program)}
              >
                <div className="min-w-0">
                  <p className="truncate font-medium">{program.name}</p>
                  <p className="truncate text-xs text-muted-foreground">{formatCareProgramSummary(program)}</p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <Badge variant={approvalStateBadgeVariant(program.approval_state)}>{program.approval_state}</Badge>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    onClick={(e) => { e.stopPropagation(); openEditDialog(program) }}
                    aria-label="Editează"
                  >
                    <Pencil className="h-4 w-4" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="text-destructive hover:text-destructive"
                    onClick={(e) => { e.stopPropagation(); setDeleteTarget(program) }}
                    aria-label="Șterge"
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <CareProgramDialog
        open={dialogOpen}
        isEditing={editingId != null}
        form={form}
        isPending={createMutation.isPending || updateMutation.isPending}
        onFieldChange={(patch) => setForm((prev) => ({ ...prev, ...patch }))}
        onCancel={closeDialog}
        onConfirm={handleConfirm}
      />

      <AlertDialog open={deleteTarget != null} onOpenChange={(next) => { if (!next) setDeleteTarget(null) }}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Ștergi programul?</AlertDialogTitle>
            <AlertDialogDescription>
              „{deleteTarget?.name}” va fi șters definitiv.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Anulează</AlertDialogCancel>
            <AlertDialogAction
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              onClick={() => { if (deleteTarget) deleteMutation.mutate(deleteTarget.id) }}
              disabled={deleteMutation.isPending}
            >
              Șterge
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
