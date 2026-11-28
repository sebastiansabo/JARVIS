import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ListTree, Pencil, Plus, Trash2 } from 'lucide-react'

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
  Select, SelectTrigger, SelectValue, SelectContent, SelectItem,
} from '@/components/ui/select'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { logisticsApi, type MappingRule } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'
import { RULE_MODES, formatRuleSummary, isRuleFormValid } from './Setari.helpers'

const RULES_QUERY_KEY = ['logistics', 'rules']

interface RuleFormState {
  name: string
  trigger_code: string
  mode: 'Simulare' | 'Activ'
  is_active: boolean
}

const EMPTY_RULE_FORM: RuleFormState = { name: '', trigger_code: '', mode: 'Simulare', is_active: true }

function ruleToForm(rule: MappingRule): RuleFormState {
  return { name: rule.name ?? '', trigger_code: rule.trigger_code, mode: rule.mode, is_active: rule.is_active }
}

function RuleDialog({
  open, isEditing, form, isPending, onFieldChange, onCancel, onConfirm,
}: {
  open: boolean
  isEditing: boolean
  form: RuleFormState
  isPending: boolean
  onFieldChange: (patch: Partial<RuleFormState>) => void
  onCancel: () => void
  onConfirm: () => void
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onCancel() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{isEditing ? 'Editează regula' : 'Regulă nouă'}</DialogTitle>
        </DialogHeader>

        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="rule-name">Nume</Label>
            <Input
              id="rule-name"
              value={form.name}
              onChange={(e) => onFieldChange({ name: e.target.value })}
              placeholder="ex. Transport către parc"
              autoFocus
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="rule-trigger">Cod declanșator</Label>
            <Input
              id="rule-trigger"
              value={form.trigger_code}
              onChange={(e) => onFieldChange({ trigger_code: e.target.value })}
              placeholder="ex. Transport in derulare"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label htmlFor="rule-mode">Mod</Label>
              <Select value={form.mode} onValueChange={(v) => onFieldChange({ mode: v as RuleFormState['mode'] })}>
                <SelectTrigger id="rule-mode">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {RULE_MODES.map((m) => <SelectItem key={m} value={m}>{m}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <div className="flex items-end justify-between gap-2 pb-1.5">
              <Label htmlFor="rule-active">Activă</Label>
              <Switch
                id="rule-active"
                checked={form.is_active}
                onCheckedChange={(v) => onFieldChange({ is_active: v })}
              />
            </div>
          </div>
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onCancel} disabled={isPending}>Anulează</Button>
          <Button type="button" onClick={onConfirm} disabled={!isRuleFormValid(form.trigger_code) || isPending}>
            Salvează
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** Setări → Reguli Dispo: event → action mapping rules
 * (GET/POST /api/logistics/rules, PUT/DELETE /api/logistics/rules/:id --
 * see jarvis/logistics/routes/rules.py). A brand-new company's first GET
 * seeds the two defaults, so this tab is never empty on first load. */
export function SetariReguli() {
  const queryClient = useQueryClient()
  const { data, isPending, error } = useQuery({
    queryKey: RULES_QUERY_KEY,
    queryFn: () => logisticsApi.listRules(),
  })
  const rules = data?.rules ?? []

  const [dialogOpen, setDialogOpen] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [form, setForm] = useState<RuleFormState>(EMPTY_RULE_FORM)
  const [deleteTarget, setDeleteTarget] = useState<MappingRule | null>(null)

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: RULES_QUERY_KEY })
  }

  const createMutation = useMutation({
    mutationFn: () => logisticsApi.createRule({
      name: form.name.trim() || undefined,
      trigger_code: form.trigger_code.trim(),
      mode: form.mode,
      is_active: form.is_active,
    }),
    onSuccess: () => { invalidate(); toast.success('Regula a fost creată.'); setDialogOpen(false) },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const updateMutation = useMutation({
    mutationFn: (id: number) => logisticsApi.updateRule(id, {
      name: form.name.trim() || undefined,
      trigger_code: form.trigger_code.trim(),
      mode: form.mode,
      is_active: form.is_active,
    }),
    onSuccess: () => { invalidate(); toast.success('Regula a fost actualizată.'); setDialogOpen(false) },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => logisticsApi.deleteRule(id),
    onSuccess: () => { invalidate(); toast.success('Regula a fost ștearsă.'); setDeleteTarget(null) },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  function openCreateDialog() {
    setEditingId(null)
    setForm(EMPTY_RULE_FORM)
    setDialogOpen(true)
  }
  function openEditDialog(rule: MappingRule) {
    setEditingId(rule.id)
    setForm(ruleToForm(rule))
    setDialogOpen(true)
  }
  function closeDialog() {
    setDialogOpen(false)
  }
  function handleConfirm() {
    if (!isRuleFormValid(form.trigger_code)) return
    if (editingId != null) updateMutation.mutate(editingId)
    else createMutation.mutate()
  }

  if (error) {
    return <EmptyState icon={<ListTree className="h-8 w-8" />} title="Eroare la încărcare" description={extractErrorMessage(error)} />
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold tracking-tight">Reguli Dispo</h3>
          <p className="text-sm text-muted-foreground">Mapează evenimentele din Dispo pe acțiuni în parc</p>
        </div>
        <Button type="button" onClick={openCreateDialog}>
          <Plus className="h-4 w-4" />
          Regulă nouă
        </Button>
      </div>

      {isPending ? (
        <div className="space-y-2">
          {[0, 1].map((i) => <Skeleton key={i} className="h-16 w-full rounded-lg" />)}
        </div>
      ) : rules.length === 0 ? (
        <EmptyState icon={<ListTree className="h-8 w-8" />} title="Nicio regulă" description="Nu există reguli configurate încă." />
      ) : (
        <Card>
          <CardContent className="divide-y p-0">
            {rules.map((rule) => (
              <div
                key={rule.id}
                className="flex items-center justify-between gap-3 px-4 py-3 cursor-pointer hover:bg-accent/40"
                onClick={() => openEditDialog(rule)}
              >
                <div className="min-w-0">
                  <p className="truncate font-medium">{rule.name || rule.trigger_code}</p>
                  <p className="truncate text-xs text-muted-foreground">{formatRuleSummary(rule)}</p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  {rule.is_active && <Badge variant="secondary">Activă</Badge>}
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    onClick={(e) => { e.stopPropagation(); openEditDialog(rule) }}
                    aria-label="Editează"
                  >
                    <Pencil className="h-4 w-4" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="text-destructive hover:text-destructive"
                    onClick={(e) => { e.stopPropagation(); setDeleteTarget(rule) }}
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

      <RuleDialog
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
            <AlertDialogTitle>Ștergi regula?</AlertDialogTitle>
            <AlertDialogDescription>
              „{deleteTarget?.name || deleteTarget?.trigger_code}” va fi ștearsă definitiv.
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
