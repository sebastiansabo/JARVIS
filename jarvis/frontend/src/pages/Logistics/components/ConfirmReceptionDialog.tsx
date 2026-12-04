// "Confirmă recepția" dialog — the Recepție -> Finalizat move gate (Flux 01,
// R4/R5/R6). Collects the bay fields PLUS a signed CMR document, the
// destinatie inspection checklist (every item ticked), and — when received
// "Cu daună" — at least one CMR-damage record carrying an overview + a detail
// photo. Uploads happen here; the dialog hands moveTask() the full
// reception ctx (cmr_document_id + checklist + has_damage) once everything the
// backend gate requires is in place.
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Upload, CircleAlert, CheckCircle2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Checkbox } from '@/components/ui/checkbox'
import { Switch } from '@/components/ui/switch'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { logisticsApi, type KanbanCard, type MoveTaskContext } from '@/api/logistics'
import { isReceptionFormValid, buildReceptionContext, type ReceptionFormState, EMPTY_RECEPTION_FORM } from '../Kanban.helpers'
import { extractErrorMessage } from '../Parc.helpers'

export interface PendingReception {
  card: KanbanCard
}

const CONDITION_WITH_DAMAGE = 'Cu daună'
// Used when the car's destinatie has no checklist configured in Setări, so a
// reception is never blocked by a missing template.
const FALLBACK_CHECKLIST = [
  'Verificare exterior', 'Verificare interior', 'Anvelope & jante', 'Documente (CMR, carte service)',
]

interface ChecklistTick { label: string; done: boolean }

export function ConfirmReceptionDialog({
  pending,
  isPending,
  onCancel,
  onConfirm,
}: {
  pending: PendingReception | null
  isPending: boolean
  onCancel: () => void
  onConfirm: (ctx: MoveTaskContext) => void
}) {
  const vehicleId = pending?.card.vehicle_id
  const destinatie = pending?.card.destinatie ?? null

  const [form, setForm] = useState<ReceptionFormState>(EMPTY_RECEPTION_FORM)
  const [checklist, setChecklist] = useState<ChecklistTick[]>([])
  const [cmrFile, setCmrFile] = useState<File | null>(null)
  const [hasDamage, setHasDamage] = useState(false)
  const [damageDesc, setDamageDesc] = useState('')
  const [overview, setOverview] = useState<File | null>(null)
  const [detail, setDetail] = useState<File | null>(null)
  const [damageCount, setDamageCount] = useState(0)
  const [addingDamage, setAddingDamage] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const { data: checklistData } = useQuery({
    queryKey: ['logistics', 'checklists'],
    queryFn: () => logisticsApi.listChecklists(),
    enabled: pending !== null,
  })

  // (Re)initialise every time a new card opens the dialog.
  useEffect(() => {
    if (!pending) return
    setForm(EMPTY_RECEPTION_FORM)
    setCmrFile(null); setHasDamage(false); setDamageDesc('')
    setOverview(null); setDetail(null); setDamageCount(0)
    const tpl = checklistData?.checklists.find((c) => c.destinatie === destinatie)
    const labels = (tpl?.items ?? []).map((i) => i.label).filter(Boolean)
    const source = labels.length ? labels : FALLBACK_CHECKLIST
    setChecklist(source.map((label) => ({ label, done: false })))
  }, [pending, checklistData, destinatie])

  const field = (k: keyof ReceptionFormState, v: string) => setForm((p) => ({ ...p, [k]: v }))
  const toggleItem = (i: number) =>
    setChecklist((p) => p.map((c, idx) => (idx === i ? { ...c, done: !c.done } : c)))

  const checklistComplete = checklist.length > 0 && checklist.every((c) => c.done)
  const damageOk = !hasDamage || damageCount > 0
  const canConfirm = isReceptionFormValid(form) && !!cmrFile && checklistComplete && damageOk
    && !submitting && !isPending && !addingDamage

  async function addDamage() {
    if (vehicleId == null || !overview || !detail) return
    setAddingDamage(true)
    try {
      const dmgForm = new FormData()
      dmgForm.append('description', damageDesc.trim() || 'Daună CMR la recepție')
      dmgForm.append('zone', 'CMR')
      dmgForm.append('source', 'Daună CMR')
      const { damage } = await logisticsApi.addDamage(vehicleId, dmgForm)
      for (const file of [overview, detail]) {
        const pf = new FormData()
        pf.append('file', file)
        pf.append('damage_id', String(damage.id))
        await logisticsApi.uploadPhoto(vehicleId, pf)
      }
      setDamageCount((n) => n + 1)
      setDamageDesc(''); setOverview(null); setDetail(null)
      toast.success('Daună CMR înregistrată (2 poze)')
    } catch (e) {
      toast.error(extractErrorMessage(e))
    } finally {
      setAddingDamage(false)
    }
  }

  async function confirm() {
    if (vehicleId == null || !cmrFile || !canConfirm) return
    setSubmitting(true)
    try {
      const docForm = new FormData()
      docForm.append('file', cmrFile)
      docForm.append('document_type', 'cmr')
      docForm.append('title', 'CMR semnat (recepție)')
      const { document } = await logisticsApi.uploadDocument(vehicleId, docForm)

      const ctx = buildReceptionContext(form)
      ctx.reception = {
        ...ctx.reception!,
        condition: hasDamage ? CONDITION_WITH_DAMAGE : form.condition.trim(),
        cmr_document_id: document.id,
        checklist: checklist.map((c) => ({ item: c.label, done: c.done })),
        has_damage: hasDamage,
      }
      onConfirm(ctx)
    } catch (e) {
      toast.error(extractErrorMessage(e))
      setSubmitting(false)
    }
  }

  return (
    <Dialog open={pending !== null} onOpenChange={(open) => { if (!open) onCancel() }}>
      <DialogContent className="sm:max-w-lg max-h-[85vh] overflow-y-auto">
        <DialogHeader><DialogTitle>Confirmă recepția</DialogTitle></DialogHeader>
        {pending && (
          <p className="-mt-2 text-xs text-muted-foreground">
            {pending.card.vehicle_model ?? pending.card.order_ref} · {pending.card.title}
          </p>
        )}

        <div className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="r-vin">VIN</Label>
            <Input id="r-vin" value={form.vin} onChange={(e) => field('vin', e.target.value)}
              placeholder="Seria de șasiu" autoFocus />
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="r-loc">Locație (ID)</Label>
              <Input id="r-loc" type="number" min={1} value={form.location_id}
                onChange={(e) => field('location_id', e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="r-pos">Poziție (ID)</Label>
              <Input id="r-pos" type="number" min={1} value={form.position_id}
                onChange={(e) => field('position_id', e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="r-keys">Chei</Label>
              <Input id="r-keys" type="number" min={0} value={form.keys}
                onChange={(e) => field('keys', e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="r-cond">Stare</Label>
            <Input id="r-cond" value={hasDamage ? CONDITION_WITH_DAMAGE : form.condition}
              onChange={(e) => field('condition', e.target.value)} disabled={hasDamage}
              placeholder="Starea mașinii la recepție" />
          </div>

          {/* CMR */}
          <div className="space-y-1.5 rounded-md border p-3">
            <Label>CMR semnat <span className="text-destructive">*</span></Label>
            <label className="flex cursor-pointer items-center gap-2 text-sm text-muted-foreground">
              <Upload className="h-4 w-4" />
              <span>{cmrFile ? cmrFile.name : 'Încarcă CMR-ul semnat (PDF/imagine)'}</span>
              <input type="file" className="hidden"
                onChange={(e) => setCmrFile(e.target.files?.[0] ?? null)} />
            </label>
          </div>

          {/* Checklist */}
          <div className="space-y-2 rounded-md border p-3">
            <Label>Checklist recepție {destinatie ? `· ${destinatie}` : ''}</Label>
            {checklist.map((c, i) => (
              <label key={c.label} className="flex items-center gap-2 text-sm">
                <Checkbox checked={c.done} onCheckedChange={() => toggleItem(i)} />
                <span>{c.label}</span>
              </label>
            ))}
            {!checklistComplete && (
              <p className="flex items-center gap-1.5 text-xs text-amber-600"><CircleAlert className="h-3.5 w-3.5" /> Bifează toate punctele.</p>
            )}
          </div>

          {/* Damage */}
          <div className="space-y-2 rounded-md border p-3">
            <div className="flex items-center justify-between">
              <Label htmlFor="r-dmg">Daună observată (CMR)</Label>
              <Switch id="r-dmg" checked={hasDamage} onCheckedChange={(v) => setHasDamage(!!v)} />
            </div>
            {hasDamage && (
              <div className="space-y-2">
                {damageCount > 0 && (
                  <p className="flex items-center gap-1.5 text-xs text-emerald-600">
                    <CheckCircle2 className="h-3.5 w-3.5" /> {damageCount} daună CMR înregistrată
                  </p>
                )}
                <Input value={damageDesc} onChange={(e) => setDamageDesc(e.target.value)}
                  placeholder="Descriere daună (ex: zgârietură portieră stânga)" />
                <div className="grid grid-cols-2 gap-2 text-xs text-muted-foreground">
                  <label className="flex cursor-pointer items-center gap-1.5 rounded border px-2 py-1.5">
                    <Upload className="h-3.5 w-3.5" /><span className="truncate">{overview ? overview.name : 'Poză de ansamblu'}</span>
                    <input type="file" className="hidden" onChange={(e) => setOverview(e.target.files?.[0] ?? null)} />
                  </label>
                  <label className="flex cursor-pointer items-center gap-1.5 rounded border px-2 py-1.5">
                    <Upload className="h-3.5 w-3.5" /><span className="truncate">{detail ? detail.name : 'Poză de detaliu'}</span>
                    <input type="file" className="hidden" onChange={(e) => setDetail(e.target.files?.[0] ?? null)} />
                  </label>
                </div>
                <Button type="button" variant="outline" size="sm" disabled={!overview || !detail || addingDamage}
                  onClick={addDamage}>
                  {addingDamage ? 'Se încarcă…' : 'Adaugă daună CMR'}
                </Button>
              </div>
            )}
          </div>
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onCancel} disabled={submitting || isPending}>Anulează</Button>
          <Button type="button" onClick={confirm} disabled={!canConfirm}>
            {submitting ? 'Se confirmă…' : 'Confirmă recepția'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
