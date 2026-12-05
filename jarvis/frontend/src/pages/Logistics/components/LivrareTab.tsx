// Fișa mașinii → "Livrare" tab (Flux 01, Task 11). Shows the delivery request,
// the readiness blockers panel (driven only by readiness.evaluate), the
// ordered accessories, and the "Marchează gata de livrare" action — disabled,
// with the blocker list as its explanation, until every blocker is cleared.
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { CheckCircle2, CircleAlert, PackageCheck } from 'lucide-react'
import { Card } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState } from '@/components/shared/EmptyState'
import { logisticsApi, type ReadinessBlocker } from '@/api/logistics'
import { extractErrorMessage } from '../Parc.helpers'
import { isDeliveryDateValid, parseAccessoriesInput } from './LivrareTab.helpers'

const ACCESSORY_TONE: Record<string, string> = {
  'În mașină': 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400',
  'Accesoriu nepregătit': 'bg-amber-500/15 text-amber-600 dark:text-amber-400',
  'Comandat': 'bg-muted text-muted-foreground',
}

function fmtDate(v: string | null | undefined): string {
  if (!v) return '—'
  const d = new Date(v.length <= 10 ? `${v}T00:00:00` : v)
  return Number.isNaN(d.getTime()) ? v : d.toLocaleDateString('ro-RO', { day: '2-digit', month: 'short', year: 'numeric' })
}

export function LivrareTab({ vehicleId, canWrite }: { vehicleId: number; canWrite: boolean }) {
  const queryClient = useQueryClient()
  const [positionId, setPositionId] = useState('')
  const [reqDate, setReqDate] = useState('')
  const [reqAccessories, setReqAccessories] = useState('')

  const { data, isLoading, isError } = useQuery({
    queryKey: ['logistics', 'delivery', vehicleId],
    queryFn: () => logisticsApi.getDeliveryDetail(vehicleId),
    enabled: Number.isFinite(vehicleId),
  })

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['logistics', 'delivery', vehicleId] })
    queryClient.invalidateQueries({ queryKey: ['logistics', 'vehicle', vehicleId] })
  }

  const markReady = useMutation({
    mutationFn: () => logisticsApi.markReady(vehicleId, Number(positionId)),
    onSuccess: () => { toast.success('Mașina este pregătită de predare'); invalidate() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  // D7: Sales requests delivery preparation. A sub-2-day date is accepted with
  // a warning (never rejected); the warning rides back in `warnings`.
  const createRequest = useMutation({
    mutationFn: () => logisticsApi.createDeliveryRequest(vehicleId, {
      delivery_date: reqDate,
      accessories: parseAccessoriesInput(reqAccessories),
    }),
    onSuccess: (res) => {
      if (res.warnings?.includes('delivery_notice_short')) {
        toast.warning('Solicitare înregistrată — preaviz sub 2 zile (acceptată cu avertizare).')
      } else {
        toast.success('Solicitare de livrare înregistrată.')
      }
      setReqDate(''); setReqAccessories('')
      invalidate()
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  if (isLoading) return <Skeleton className="h-96 w-full" />
  if (isError || !data) return <EmptyState title="Livrarea nu a putut fi încărcată" description="Încearcă din nou." />

  const { request, ready, blockers, accessories } = data

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {/* Solicitare de livrare */}
      <Card className="p-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="font-semibold">Solicitare de livrare</h2>
          {request?.provisional && <Badge variant="outline" className="text-amber-600">Provizorie</Badge>}
        </div>
        {!request ? (
          canWrite ? (
            <div className="space-y-3">
              <p className="text-sm text-muted-foreground">
                Nu există încă o solicitare de livrare. Programează pregătirea pentru client.
              </p>
              <div className="space-y-1.5">
                <Label htmlFor="req-date">Dată livrare dorită</Label>
                <Input id="req-date" type="date" value={reqDate} onChange={(e) => setReqDate(e.target.value)} />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="req-acc">Accesorii comandate (opțional, unul pe linie)</Label>
                <Textarea id="req-acc" rows={2} value={reqAccessories}
                  onChange={(e) => setReqAccessories(e.target.value)}
                  placeholder="Covorașe&#10;Set roți iarnă" />
              </div>
              <Button
                disabled={!isDeliveryDateValid(reqDate) || createRequest.isPending}
                onClick={() => createRequest.mutate()}
              >
                {createRequest.isPending ? 'Se trimite…' : 'Solicită livrarea'}
              </Button>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">Nu există încă o solicitare de livrare.</p>
          )
        ) : (
          <div className="space-y-2 text-sm">
            <Row label="Dată livrare" value={fmtDate(request.delivery_date)} />
            <Row label="Status" value={request.status} />
            <Row label="Dată garanție / numere" value={fmtDate(request.warranty_start_date)} />
            {request.short_notice && (
              <div className="mt-2 flex items-center gap-2 rounded-md bg-amber-500/10 px-3 py-2 text-amber-700 dark:text-amber-400">
                <CircleAlert className="h-4 w-4 shrink-0" />
                <span>Preaviz sub 2 zile — livrarea a fost acceptată, dar cu avertizare.</span>
              </div>
            )}
          </div>
        )}
      </Card>

      {/* Blocaje de livrare */}
      <Card className="p-5">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="font-semibold">Blocaje de livrare</h2>
          {ready
            ? <Badge className="bg-emerald-500/15 text-emerald-600 dark:text-emerald-400">Fără blocaje</Badge>
            : <Badge variant="outline">{blockers.length} {blockers.length === 1 ? 'blocaj' : 'blocaje'}</Badge>}
        </div>
        {ready ? (
          <div className="flex items-center gap-2 text-sm text-emerald-600 dark:text-emerald-400">
            <CheckCircle2 className="h-4 w-4" /> Toate verificările sunt închise.
          </div>
        ) : (
          <ul className="space-y-2">
            {blockers.map((b: ReadinessBlocker) => (
              <li key={b.kind} className="flex items-start gap-2 text-sm">
                <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />
                <div>
                  <span className="font-medium">{b.label}</span>
                  <span className="text-muted-foreground"> · {b.owner}</span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* Accesorii */}
      <Card className="p-5 lg:col-span-2">
        <h2 className="mb-3 font-semibold">Accesorii comandate</h2>
        {accessories.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nicio listă de accesorii.</p>
        ) : (
          <ul className="divide-y">
            {accessories.map((a) => (
              <li key={a.id} className="flex items-center justify-between py-2 text-sm">
                <span>{a.name}</span>
                <Badge className={ACCESSORY_TONE[a.status] ?? ''} variant="secondary">{a.status}</Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* Marchează gata de livrare */}
      <Card className="p-5 lg:col-span-2">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-semibold">Pregătit de predare</h2>
            <p className="text-sm text-muted-foreground">
              {ready
                ? 'Toate blocajele sunt închise — mașina poate fi marcată gata de predare.'
                : 'Închide toate blocajele de mai sus înainte de a marca gata de predare.'}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Input className="w-32" type="number" min={1} placeholder="ID poziție"
              value={positionId} onChange={(e) => setPositionId(e.target.value)} disabled={!ready || !canWrite} />
            <Button disabled={!ready || !canWrite || !positionId || markReady.isPending}
              onClick={() => markReady.mutate()}>
              <PackageCheck className="h-4 w-4" /> Marchează gata de livrare
            </Button>
          </div>
        </div>
      </Card>
    </div>
  )
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium">{value}</span>
    </div>
  )
}
