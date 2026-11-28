import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { CheckSquare, Plus, Trash2 } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Input } from '@/components/ui/input'
import { Checkbox } from '@/components/ui/checkbox'
import { EmptyState } from '@/components/shared/EmptyState'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { logisticsApi, type ChecklistDestinatie, type ChecklistItem, type LogisticsChecklist } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'
import {
  addChecklistItem,
  formatChecklistItemsSummary,
  removeChecklistItem,
  renameChecklistItem,
  sortChecklistsByDestinatie,
  toggleChecklistItemDone,
} from './Setari.helpers'

const CHECKLISTS_QUERY_KEY = ['logistics', 'checklists']

function ChecklistEditorDialog({
  open, destinatie, items, isPending, newItemLabel,
  onNewItemLabelChange, onToggleDone, onRenameItem, onRemoveItem, onAddItem, onCancel, onSave,
}: {
  open: boolean
  destinatie: ChecklistDestinatie | null
  items: ChecklistItem[]
  isPending: boolean
  newItemLabel: string
  onNewItemLabelChange: (value: string) => void
  onToggleDone: (index: number) => void
  onRenameItem: (index: number, label: string) => void
  onRemoveItem: (index: number) => void
  onAddItem: () => void
  onCancel: () => void
  onSave: () => void
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onCancel() }}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Checklist · {destinatie}</DialogTitle>
        </DialogHeader>

        <div className="space-y-2">
          {items.length === 0 && (
            <p className="text-sm text-muted-foreground">Niciun pas definit încă.</p>
          )}
          {items.map((item, index) => (
            <div key={index} className="flex items-center gap-2">
              <Checkbox checked={item.done} onCheckedChange={() => onToggleDone(index)} />
              <Input
                value={item.label}
                onChange={(e) => onRenameItem(index, e.target.value)}
                className="h-8"
              />
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="h-8 w-8 text-destructive hover:text-destructive"
                onClick={() => onRemoveItem(index)}
                aria-label="Șterge pasul"
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            </div>
          ))}

          <div className="flex gap-2 pt-1">
            <Input
              value={newItemLabel}
              onChange={(e) => onNewItemLabelChange(e.target.value)}
              placeholder="Pas nou..."
              className="h-8"
              onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); onAddItem() } }}
            />
            <Button type="button" variant="outline" size="sm" onClick={onAddItem} disabled={!newItemLabel.trim()}>
              <Plus className="h-3.5 w-3.5" />
              Pas
            </Button>
          </div>
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onCancel} disabled={isPending}>Anulează</Button>
          <Button type="button" onClick={onSave} disabled={isPending}>Salvează</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** Setări → Checklisturi: one checklist per destinație (GET /api/
 * logistics/checklists, PUT /api/logistics/checklists/:destinatie -- see
 * jarvis/logistics/routes/checklists.py). A brand-new company's first GET
 * seeds the four destinație defaults, so this tab is never empty on first
 * load. Editing opens a dialog over the full items[] for one destinatie;
 * saving is a full-replace upsert (never appends server-side). */
export function SetariChecklisturi() {
  const queryClient = useQueryClient()
  const { data, isPending, error } = useQuery({
    queryKey: CHECKLISTS_QUERY_KEY,
    queryFn: () => logisticsApi.listChecklists(),
  })
  const checklists = sortChecklistsByDestinatie(data?.checklists ?? [])

  const [editingDestinatie, setEditingDestinatie] = useState<ChecklistDestinatie | null>(null)
  const [items, setItems] = useState<ChecklistItem[]>([])
  const [newItemLabel, setNewItemLabel] = useState('')

  const saveMutation = useMutation({
    mutationFn: ({ destinatie, items: payload }: { destinatie: ChecklistDestinatie; items: ChecklistItem[] }) =>
      logisticsApi.updateChecklist(destinatie, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: CHECKLISTS_QUERY_KEY })
      toast.success('Checklist-ul a fost actualizat.')
      setEditingDestinatie(null)
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  function openEditor(checklist: LogisticsChecklist) {
    setEditingDestinatie(checklist.destinatie)
    setItems(checklist.items)
    setNewItemLabel('')
  }
  function closeEditor() {
    setEditingDestinatie(null)
  }
  function handleSave() {
    if (!editingDestinatie) return
    saveMutation.mutate({ destinatie: editingDestinatie, items })
  }
  function handleAddItem() {
    setItems((prev) => addChecklistItem(prev, newItemLabel))
    setNewItemLabel('')
  }

  if (error) {
    return <EmptyState icon={<CheckSquare className="h-8 w-8" />} title="Eroare la încărcare" description={extractErrorMessage(error)} />
  }

  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-base font-semibold tracking-tight">Checklisturi pe destinație</h3>
        <p className="text-sm text-muted-foreground">Pașii obligatorii pentru fiecare destinație a mașinii</p>
      </div>

      {isPending ? (
        <div className="space-y-2">
          {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-16 w-full rounded-lg" />)}
        </div>
      ) : checklists.length === 0 ? (
        <EmptyState icon={<CheckSquare className="h-8 w-8" />} title="Niciun checklist" description="Nu există checklisturi configurate încă." />
      ) : (
        <Card>
          <CardContent className="divide-y p-0">
            {checklists.map((checklist) => (
              <div
                key={checklist.destinatie}
                className="flex items-center justify-between gap-3 px-4 py-3 cursor-pointer hover:bg-accent/40"
                onClick={() => openEditor(checklist)}
              >
                <div className="min-w-0">
                  <p className="font-medium">{checklist.destinatie}</p>
                  <p className="truncate text-xs text-muted-foreground">{formatChecklistItemsSummary(checklist.items)}</p>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <ChecklistEditorDialog
        open={editingDestinatie != null}
        destinatie={editingDestinatie}
        items={items}
        isPending={saveMutation.isPending}
        newItemLabel={newItemLabel}
        onNewItemLabelChange={setNewItemLabel}
        onToggleDone={(index) => setItems((prev) => toggleChecklistItemDone(prev, index))}
        onRenameItem={(index, label) => setItems((prev) => renameChecklistItem(prev, index, label))}
        onRemoveItem={(index) => setItems((prev) => removeChecklistItem(prev, index))}
        onAddItem={handleAddItem}
        onCancel={closeEditor}
        onSave={handleSave}
      />
    </div>
  )
}
