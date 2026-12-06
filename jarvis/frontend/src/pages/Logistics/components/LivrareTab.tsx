// Fișa mașinii → "Livrare" tab (Flux 01, Task 11). Shows the delivery request,
// the readiness blockers panel (driven only by readiness.evaluate), the
// ordered accessories, and the "Marchează gata de livrare" action — disabled,
// with the blocker list as its explanation, until every blocker is cleared.
import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { CheckCircle2, CircleAlert, PackageCheck, Upload, FileCheck2, CalendarClock } from 'lucide-react'
import { Card } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Select, SelectTrigger, SelectValue, SelectContent, SelectItem,
} from '@/components/ui/select'
import { EmptyState } from '@/components/shared/EmptyState'
import { logisticsApi, type DeliveryAccessory, type ReadinessBlocker } from '@/api/logistics'
import { extractErrorMessage } from '../Parc.helpers'
import { isDeliveryDateValid, parseAccessoriesInput } from './LivrareTab.helpers'

const ACCESSORY_TONE: Record<string, string> = {
  'În mașină': 'bg-emerald-500/15 text-emerald-600 dark:text-emerald-400',
  'Accesoriu nepregătit': 'bg-amber-500/15 text-amber-600 dark:text-amber-400',
  'Comandat': 'bg-muted text-muted-foreground',
}

const ACCESSORY_STATUSES = ['Comandat', 'Accesoriu nepregătit', 'În mașină'] as const

function fmtDate(v: string | null | undefined): string {
  if (!v) return '—'
  const d = new Date(v.length <= 10 ? `${v}T00:00:00` : v)
  return Number.isNaN(d.getTime()) ? v : d.toLocaleDateString('ro-RO', { day: '2-digit', month: 'short', year: 'numeric' })
}

/** `canWrite` — the Sales delivery-surface actions (create request, change
 *  date, add accessories; all `delivery_surface_required`). `canManage` — the
 *  Logistică-only actions (set accessory status, upload documents, mark ready;
 *  all `logistics_required`), so a `can_request_delivery`-only Sales user on
 *  the D7 surface never sees a control that would 403. Warranty is gated
 *  separately by the payload's `is_dispo`. */
export function LivrareTab({ vehicleId, canWrite, canManage }: {
  vehicleId: number; canWrite: boolean; canManage: boolean
}) {
  const queryClient = useQueryClient()
  const [positionId, setPositionId] = useState('')
  const [reqDate, setReqDate] = useState('')
  const [reqAccessories, setReqAccessories] = useState('')
  const [newDate, setNewDate] = useState('')
  const [newReason, setNewReason] = useState('')
  const [warrantyDate, setWarrantyDate] = useState('')
  const [newAccessory, setNewAccessory] = useState('')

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

  // Reschedule — a sub-2-day new date re-warns; the change never clears a blocker.
  const changeDate = useMutation({
    mutationFn: () => logisticsApi.changeDeliveryDate(vehicleId, newDate, newReason.trim() || undefined),
    onSuccess: (res) => {
      if (res.warnings?.includes('delivery_notice_short')) {
        toast.warning('Dată schimbată — preaviz sub 2 zile (acceptată cu avertizare).')
      } else {
        toast.success('Data livrării a fost schimbată.')
      }
      setNewDate(''); setNewReason(''); invalidate()
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  // Warranty (= plates) date — Dispo only (the route enforces the group).
  const setWarranty = useMutation({
    mutationFn: () => logisticsApi.setWarranty(vehicleId, warrantyDate),
    onSuccess: () => { toast.success('Dată garanție / numere setată.'); setWarrantyDate(''); invalidate() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  // Upload the fiscal certificate / insurance and link it onto the request.
  const uploadDoc = useMutation({
    mutationFn: async ({ slot, file }: { slot: 'fiscal' | 'insurance'; file: File }) => {
      const form = new FormData()
      form.append('file', file)
      form.append('document_type', slot === 'fiscal' ? 'certificat_fiscal' : 'asigurare')
      form.append('title', slot === 'fiscal' ? 'Certificat fiscal' : 'Asigurare')
      const { document } = await logisticsApi.uploadDocument(vehicleId, form)
      return logisticsApi.linkDeliveryDocuments(
        vehicleId,
        slot === 'fiscal' ? { fiscal_cert_document_id: document.id } : { insurance_document_id: document.id },
      )
    },
    onSuccess: () => { toast.success('Document încărcat și atașat.'); invalidate() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  const addAccessories = useMutation({
    mutationFn: () => logisticsApi.addAccessories(vehicleId, parseAccessoriesInput(newAccessory)),
    onSuccess: () => { toast.success('Accesorii adăugate.'); setNewAccessory(''); invalidate() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  const setAccessoryStatus = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) =>
      logisticsApi.setAccessoryStatus(id, status),
    onSuccess: () => { toast.success('Status accesoriu actualizat.'); invalidate() },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  if (isLoading) return <Skeleton className="h-96 w-full" />
  if (isError || !data) return <EmptyState title="Livrarea nu a putut fi încărcată" description="Încearcă din nou." />

  const { request, ready, blockers, accessories, is_dispo } = data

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
            {request.short_notice && (
              <div className="mt-2 flex items-center gap-2 rounded-md bg-amber-500/10 px-3 py-2 text-amber-700 dark:text-amber-400">
                <CircleAlert className="h-4 w-4 shrink-0" />
                <span>Preaviz sub 2 zile — livrarea a fost acceptată, dar cu avertizare.</span>
              </div>
            )}
            {canWrite && (
              <div className="mt-3 space-y-2 border-t pt-3">
                <Label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <CalendarClock className="h-3.5 w-3.5" /> Schimbă data livrării
                </Label>
                <div className="flex flex-wrap items-center gap-2">
                  <Input type="date" className="w-40" value={newDate} onChange={(e) => setNewDate(e.target.value)} />
                  <Input className="min-w-[8rem] flex-1" placeholder="Motiv (opțional)"
                    value={newReason} onChange={(e) => setNewReason(e.target.value)} />
                  <Button variant="outline" size="sm"
                    disabled={!isDeliveryDateValid(newDate) || changeDate.isPending}
                    onClick={() => changeDate.mutate()}>
                    Reprogramează
                  </Button>
                </div>
                <p className="text-xs text-muted-foreground">
                  Schimbarea datei nu închide niciun blocaj.
                </p>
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

      {/* Documente și numere */}
      {request && (
        <Card className="p-5 lg:col-span-2">
          <h2 className="mb-3 font-semibold">Documente și numere</h2>
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Dată garanție / numere</Label>
              {is_dispo ? (
                <div className="flex items-center gap-2">
                  <Input type="date" className="w-40"
                    value={warrantyDate || (request.warranty_start_date ?? '').slice(0, 10)}
                    onChange={(e) => setWarrantyDate(e.target.value)} />
                  <Button variant="outline" size="sm" disabled={!warrantyDate || setWarranty.isPending}
                    onClick={() => setWarranty.mutate()}>Salvează</Button>
                </div>
              ) : (
                <p className="text-sm font-medium">
                  {fmtDate(request.warranty_start_date)}
                  <span className="ml-2 text-xs font-normal text-muted-foreground">(doar Dispo)</span>
                </p>
              )}
            </div>
            <DocSlot label="Certificat fiscal" linked={request.fiscal_cert_document_id != null}
              disabled={!canManage || uploadDoc.isPending}
              onFile={(file) => uploadDoc.mutate({ slot: 'fiscal', file })} />
            <DocSlot label="Asigurare (RCA)" linked={request.insurance_document_id != null}
              disabled={!canManage || uploadDoc.isPending}
              onFile={(file) => uploadDoc.mutate({ slot: 'insurance', file })} />
          </div>
        </Card>
      )}

      {/* Accesorii */}
      <Card className="p-5 lg:col-span-2">
        <h2 className="mb-3 font-semibold">Accesorii comandate</h2>
        {accessories.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nicio listă de accesorii.</p>
        ) : (
          <ul className="divide-y">
            {accessories.map((a: DeliveryAccessory) => (
              <li key={a.id} className="flex items-center justify-between gap-2 py-2 text-sm">
                <span className="min-w-0 truncate">{a.name}</span>
                {canManage ? (
                  <Select value={a.status} onValueChange={(status) => setAccessoryStatus.mutate({ id: a.id, status })}>
                    <SelectTrigger className="h-7 w-44 text-xs"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {ACCESSORY_STATUSES.map((s) => <SelectItem key={s} value={s}>{s}</SelectItem>)}
                    </SelectContent>
                  </Select>
                ) : (
                  <Badge className={ACCESSORY_TONE[a.status] ?? ''} variant="secondary">{a.status}</Badge>
                )}
              </li>
            ))}
          </ul>
        )}
        {request && canWrite && (
          <div className="mt-3 flex flex-wrap items-center gap-2 border-t pt-3">
            <Input className="min-w-[10rem] flex-1" placeholder="Adaugă accesorii (unul pe linie sau separate prin virgulă)"
              value={newAccessory} onChange={(e) => setNewAccessory(e.target.value)} />
            <Button variant="outline" size="sm"
              disabled={parseAccessoriesInput(newAccessory).length === 0 || addAccessories.isPending}
              onClick={() => addAccessories.mutate()}>
              Adaugă
            </Button>
          </div>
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
              value={positionId} onChange={(e) => setPositionId(e.target.value)} disabled={!ready || !canManage} />
            <Button disabled={!ready || !canManage || !positionId || markReady.isPending}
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

function DocSlot({
  label, linked, disabled, onFile,
}: {
  label: string
  linked: boolean
  disabled: boolean
  onFile: (file: File) => void
}) {
  return (
    <div className="space-y-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      {linked && (
        <p className="flex items-center gap-1.5 text-xs text-emerald-600 dark:text-emerald-400">
          <FileCheck2 className="h-3.5 w-3.5" /> Atașat
        </p>
      )}
      <label className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm text-muted-foreground ${disabled ? 'pointer-events-none opacity-50' : 'hover:border-primary/40'}`}>
        <Upload className="h-4 w-4 shrink-0" />
        <span className="truncate">{linked ? 'Înlocuiește' : 'Încarcă'}</span>
        <input type="file" className="hidden" disabled={disabled}
          onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f) }} />
      </label>
    </div>
  )
}
