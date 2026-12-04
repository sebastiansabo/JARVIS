import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useLocation, useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { PackageCheck } from 'lucide-react'

import { EmptyState } from '@/components/shared/EmptyState'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { cn } from '@/lib/utils'
import { logisticsApi, type StageCard, type StageColumn } from '@/api/logistics'
import { useLogisticsCompanyScope } from '@/stores/logisticsStore'
import { extractErrorMessage } from './Parc.helpers'
import { canMarkDelivered, stageChipVariant, toStageColumns, totalCars } from './StageBoard.helpers'

/** A reception/blocker/claim ETA, shown as a short RO date beside its chip —
 * omitted when the value isn't a parseable timestamp. */
function formatChipEta(eta: string | null | undefined): string | null {
  if (!eta) return null
  const parsed = new Date(eta)
  if (Number.isNaN(parsed.getTime())) return null
  return parsed.toLocaleDateString('ro-RO', { day: 'numeric', month: 'short' })
}

function StageCardTile({
  card,
  onOpen,
  onDeliver,
}: {
  card: StageCard
  onOpen: (card: StageCard) => void
  onDeliver: (card: StageCard) => void
}) {
  return (
    <div
      role="button"
      tabIndex={0}
      onClick={() => onOpen(card)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onOpen(card)
        }
      }}
      className={cn(
        'cursor-pointer space-y-1.5 rounded-md border bg-card p-2.5 shadow-sm transition-all',
        'hover:border-primary/40 hover:shadow-md focus:outline-none focus-visible:ring-2 focus-visible:ring-primary/40',
      )}
    >
      <div className="truncate text-sm font-medium text-foreground">
        {card.model || card.order_ref}
      </div>
      <div className="truncate text-xs text-muted-foreground">
        {card.order_ref}
        {card.vin ? <> <span className="text-muted-foreground/60">·</span> {card.vin}</> : null}
      </div>

      {card.chips.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {card.chips.map((chip, i) => {
            const eta = formatChipEta(chip.eta)
            return (
              <Badge key={`${chip.label}-${i}`} variant={stageChipVariant(chip.tone)} className="text-[10px]">
                {chip.label}{eta ? ` · ${eta}` : ''}
              </Badge>
            )
          })}
        </div>
      )}

      <div className="flex items-center justify-between gap-2 border-t pt-1.5">
        <span className="truncate text-[11px] text-muted-foreground">{card.owner || '—'}</span>
        {canMarkDelivered(card) && (
          <Button
            type="button"
            variant="outline"
            size="xs"
            className="shrink-0 gap-1"
            onClick={(e) => {
              e.stopPropagation()
              onDeliver(card)
            }}
          >
            <PackageCheck className="h-3.5 w-3.5" />
            Predat
          </Button>
        )}
      </div>
    </div>
  )
}

function StageBoardColumn({
  column,
  isLoading,
  onOpen,
  onDeliver,
}: {
  column: StageColumn
  isLoading: boolean
  onOpen: (card: StageCard) => void
  onDeliver: (card: StageCard) => void
}) {
  return (
    <div className="flex w-[280px] shrink-0 flex-col rounded-lg border bg-muted/30">
      <div className="flex items-center justify-between border-b px-3 py-2">
        <span className="text-sm font-semibold">{column.label}</span>
        <Badge variant="secondary" className="h-5 px-1.5 text-xs tabular-nums">{column.cars.length}</Badge>
      </div>
      <div className="max-h-[calc(100vh-20rem)] min-h-[6rem] flex-1 overflow-y-auto p-2">
        {isLoading ? (
          <div className="space-y-2">
            {[0, 1].map((i) => <Skeleton key={i} className="h-[92px] w-full rounded-md" />)}
          </div>
        ) : column.cars.length === 0 ? (
          <div className="py-6 text-center text-xs text-muted-foreground">—</div>
        ) : (
          <div className="space-y-2">
            {column.cars.map((card) => (
              <StageCardTile key={card.id} card={card} onOpen={onOpen} onDeliver={onDeliver} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

/** The Flux-01 process board — the PRIMARY Parc view. A read-only reflection
 * of the engine: cars flow left→right through the six derived stages
 * (În tranzit → Recepționat → Daună/Reparație → În pregătire livrare →
 * Pregătit de predare → Predat). Cards never drag (the gates are the only
 * mover); a card click opens the Fișă, and a `Pregătit de predare` card offers
 * "Predat" (mark delivered → Livrat client outbound). ParcWorkspace owns the
 * page title + tab bar + tenant switcher. */
export function StageBoard() {
  const navigate = useNavigate()
  const location = useLocation()
  const queryClient = useQueryClient()
  const scope = useLogisticsCompanyScope()

  const { data, isFetching, error } = useQuery({
    queryKey: ['logistics', 'stages', scope],
    queryFn: () => logisticsApi.getStages(scope),
  })

  const columns = useMemo(() => toStageColumns(data), [data])
  const total = totalCars(columns)

  const [pendingDeliver, setPendingDeliver] = useState<StageCard | null>(null)

  const deliverMutation = useMutation({
    mutationFn: (card: StageCard) => logisticsApi.markDelivered(card.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['logistics', 'stages'] })
      // The register/board/today views also reflect `predare`.
      queryClient.invalidateQueries({ queryKey: ['logistics', 'vehicles'] })
      toast.success('Mașina a fost marcată ca predată clientului.')
      setPendingDeliver(null)
    },
    onError: (err) => {
      toast.error(extractErrorMessage(err))
    },
  })

  function handleOpen(card: StageCard) {
    navigate(`/app/service/parc/${card.id}${location.search}`)
  }

  return (
    <div className="space-y-4">
      {error ? (
        <EmptyState title="Eroare la încărcare" description={extractErrorMessage(error)} />
      ) : !isFetching && total === 0 ? (
        <EmptyState title="Nicio mașină" description="Nicio mașină în flux pentru selecția curentă." />
      ) : (
        <div className="flex gap-3 overflow-x-auto pb-2">
          {columns.map((column) => (
            <StageBoardColumn
              key={column.key}
              column={column}
              isLoading={isFetching && !data}
              onOpen={handleOpen}
              onDeliver={setPendingDeliver}
            />
          ))}
        </div>
      )}

      <Dialog open={pendingDeliver !== null} onOpenChange={(open) => { if (!open) setPendingDeliver(null) }}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Marchează predat clientului</DialogTitle>
            <DialogDescription>
              {pendingDeliver
                ? `${pendingDeliver.model || pendingDeliver.order_ref} · ${pendingDeliver.order_ref} va fi marcată ca predată clientului și raportată în Dispo (Livrat client). Acțiunea nu poate fi anulată.`
                : ''}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="ghost"
              onClick={() => setPendingDeliver(null)}
              disabled={deliverMutation.isPending}
            >
              Anulează
            </Button>
            <Button
              type="button"
              onClick={() => { if (pendingDeliver) deliverMutation.mutate(pendingDeliver) }}
              disabled={deliverMutation.isPending}
            >
              Marchează predat
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
