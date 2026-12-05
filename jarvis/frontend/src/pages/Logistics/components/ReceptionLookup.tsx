// Yard reception lookup (Task 10, R1/R2). Mobile-first: scan or type a VIN,
// see one of the four outcomes plainly, and act in as few taps as possible —
// a complete (17-char) VIN auto-looks-up, so a scan needs only the action tap.
// In-transit cars open the existing "Confirmă recepția" flow; unknown / Curtici
// VINs are received "în clarificare".
import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ScanLine, PackageOpen, FileQuestion, ArrowRight } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Badge } from '@/components/ui/badge'
import {
  Dialog, DialogContent, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import {
  logisticsApi,
  type KanbanCard,
  type MoveTaskContext,
  type ReceptionLookupResult,
  type ReceptionLookupTask,
  type ReceptionLookupVehicle,
} from '@/api/logistics'
import { useNavigate } from 'react-router-dom'
import { extractErrorMessage } from '../Parc.helpers'
import { canClarify, isCompleteVin, normalizeVin, receptionOutcome } from '../ReceptionLookup.helpers'
import { ConfirmReceptionDialog, type PendingReception } from './ConfirmReceptionDialog'

/** Adapt a lookup's vehicle+task into the KanbanCard shape ConfirmReceptionDialog
 *  consumes (its `card.id` is the reception TASK id — the move target). */
function cardFromLookup(vehicle: ReceptionLookupVehicle, task: ReceptionLookupTask): KanbanCard {
  return {
    id: task.id,
    title: task.action,
    type: task.type,
    vehicle_id: vehicle.id,
    vehicle_model: vehicle.model,
    order_ref: vehicle.order_ref,
    destinatie: vehicle.destinatie,
    location_name: null,
    position_code: null,
    assignee: task.assignee,
    due_at: task.due_at,
    flow_step: task.flow_step,
    dependency_open: false,
  }
}

export function ReceptionLookup({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [vin, setVin] = useState('')
  const [result, setResult] = useState<ReceptionLookupResult | null>(null)
  const [note, setNote] = useState('')
  const [pendingReception, setPendingReception] = useState<PendingReception | null>(null)

  useEffect(() => {
    if (!open) {
      setVin(''); setResult(null); setNote(''); setPendingReception(null)
    }
  }, [open])

  const lookup = useMutation({
    mutationFn: (raw: string) => logisticsApi.getReceptionLookup(normalizeVin(raw)),
    onSuccess: (data) => setResult(data),
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  const clarify = useMutation({
    mutationFn: () => logisticsApi.createUnmatchedReception(normalizeVin(vin), note.trim() || undefined),
    onSuccess: () => {
      toast.success('Recepție în clarificare înregistrată. Dispo a fost notificat.')
      queryClient.invalidateQueries({ queryKey: ['logistics'] })
      // Re-look up the now-placeholder car so it resolves to 'tranzit' and the
      // receiver can open the reception in the same flow.
      lookup.mutate(vin)
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  const move = useMutation({
    mutationFn: ({ taskId, ctx }: { taskId: number; ctx: MoveTaskContext }) =>
      logisticsApi.moveTask(taskId, 'Finalizat', ctx),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['logistics'] })
      toast.success('Recepție confirmată.')
      setPendingReception(null)
      onOpenChange(false)
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  function runLookup() {
    if (!isCompleteVin(vin)) return
    lookup.mutate(vin)
  }

  function onVinChange(raw: string) {
    const next = normalizeVin(raw)
    setVin(next)
    setResult(null)
    // Auto-search once a full VIN is in (a scan fills all 17 at once).
    if (isCompleteVin(next)) lookup.mutate(next)
  }

  function openReception() {
    if (result?.match !== 'tranzit' || !result.vehicle || !result.task) return
    setPendingReception({ card: cardFromLookup(result.vehicle, result.task) })
  }

  const outcome = result ? receptionOutcome(result.match) : null
  const toneClass =
    outcome?.tone === 'ready' ? 'border-primary/40 bg-primary/5'
      : outcome?.tone === 'done' ? 'border-emerald-500/30 bg-emerald-500/10'
        : 'border-amber-500/30 bg-amber-500/10'

  return (
    <>
      <Dialog open={open && pendingReception === null} onOpenChange={onOpenChange}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <ScanLine className="h-4 w-4" /> Recepție în curte
            </DialogTitle>
          </DialogHeader>

          <div className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="rl-vin">VIN (scanează sau tastează)</Label>
              <div className="flex gap-2">
                <Input
                  id="rl-vin"
                  value={vin}
                  onChange={(e) => onVinChange(e.target.value)}
                  onKeyDown={(e) => { if (e.key === 'Enter') runLookup() }}
                  placeholder="17 caractere"
                  autoFocus
                  autoCapitalize="characters"
                  maxLength={17}
                  className="font-mono"
                />
                <Button type="button" onClick={runLookup} disabled={!isCompleteVin(vin) || lookup.isPending}>
                  Caută
                </Button>
              </div>
              {vin.length > 0 && !isCompleteVin(vin) && (
                <p className="text-xs text-muted-foreground">{vin.length}/17 caractere</p>
              )}
            </div>

            {outcome && result && (
              <div className={`space-y-2 rounded-md border p-3 ${toneClass}`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium">{outcome.label}</span>
                  {result.vehicle && <Badge variant="outline">{result.vehicle.order_ref}</Badge>}
                  {!result.vehicle && result.dispo && <Badge variant="outline">{result.dispo.order_ref ?? '—'}</Badge>}
                </div>
                {(result.vehicle?.model || result.dispo?.model) && (
                  <p className="text-sm text-muted-foreground">{result.vehicle?.model ?? result.dispo?.model}</p>
                )}
                <p className="text-xs text-muted-foreground">{outcome.hint}</p>

                {result.match === 'tranzit' && (
                  <Button type="button" className="w-full gap-1" onClick={openReception}>
                    <PackageOpen className="h-4 w-4" /> Deschide recepția
                  </Button>
                )}

                {result.match === 'parc' && result.vehicle && (
                  <Button
                    type="button" variant="outline" className="w-full gap-1"
                    onClick={() => { onOpenChange(false); navigate(`/app/service/parc/${result.vehicle!.id}`) }}
                  >
                    <ArrowRight className="h-4 w-4" /> Deschide fișa
                  </Button>
                )}

                {canClarify(result.match) && (
                  <div className="space-y-2">
                    <Textarea
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      placeholder="Notă pentru Dispo (opțional)"
                      rows={2}
                    />
                    <Button
                      type="button" variant="outline" className="w-full gap-1"
                      onClick={() => clarify.mutate()} disabled={clarify.isPending}
                    >
                      <FileQuestion className="h-4 w-4" />
                      {clarify.isPending ? 'Se înregistrează…' : 'Recepționează în clarificare'}
                    </Button>
                  </div>
                )}
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>

      <ConfirmReceptionDialog
        pending={pendingReception}
        isPending={move.isPending}
        onCancel={() => setPendingReception(null)}
        onConfirm={(ctx) => {
          if (pendingReception) move.mutate({ taskId: pendingReception.card.id, ctx })
        }}
      />
    </>
  )
}
