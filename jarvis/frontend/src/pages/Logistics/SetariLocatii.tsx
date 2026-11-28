import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ChevronDown, ChevronRight, MapPin, Pencil, Plus, Trash2, X } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { EmptyState } from '@/components/shared/EmptyState'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
  AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { logisticsApi, type LogisticsLocation } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'
import { isLocationFormValid, isPositionCodeValid } from './Setari.helpers'

const LOCATIONS_QUERY_KEY = ['logistics', 'locations']

interface LocationFormState {
  name: string
  code: string
}

const EMPTY_LOCATION_FORM: LocationFormState = { name: '', code: '' }

function LocationDialog({
  open, isEditing, form, isPending, onFieldChange, onCancel, onConfirm,
}: {
  open: boolean
  isEditing: boolean
  form: LocationFormState
  isPending: boolean
  onFieldChange: (patch: Partial<LocationFormState>) => void
  onCancel: () => void
  onConfirm: () => void
}) {
  return (
    <Dialog open={open} onOpenChange={(next) => { if (!next) onCancel() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{isEditing ? 'Editează locația' : 'Locație nouă'}</DialogTitle>
        </DialogHeader>

        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="location-name">Nume</Label>
            <Input
              id="location-name"
              value={form.name}
              onChange={(e) => onFieldChange({ name: e.target.value })}
              placeholder="ex. Calea Turzii"
              autoFocus
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="location-code">Cod</Label>
            <Input
              id="location-code"
              value={form.code}
              onChange={(e) => onFieldChange({ code: e.target.value })}
              placeholder="ex. CT-01"
              disabled={isEditing}
            />
            {isEditing && <p className="text-xs text-muted-foreground">Codul nu poate fi modificat.</p>}
          </div>
        </div>

        <DialogFooter>
          <Button type="button" variant="ghost" onClick={onCancel} disabled={isPending}>Anulează</Button>
          <Button type="button" onClick={onConfirm} disabled={!isLocationFormValid(form.name, form.code) || isPending}>
            Salvează
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function LocationRow({
  location, isExpanded, newPositionCode, isMutating,
  onToggleExpand, onEdit, onDelete, onNewPositionCodeChange, onAddPosition, onDeletePosition,
}: {
  location: LogisticsLocation
  isExpanded: boolean
  newPositionCode: string
  isMutating: boolean
  onToggleExpand: () => void
  onEdit: () => void
  onDelete: () => void
  onNewPositionCodeChange: (value: string) => void
  onAddPosition: () => void
  onDeletePosition: (positionId: number) => void
}) {
  return (
    <div>
      <div className="flex items-center justify-between gap-3 px-4 py-3">
        <button
          type="button"
          onClick={onToggleExpand}
          className="flex min-w-0 flex-1 items-center gap-2 text-left"
        >
          {isExpanded ? <ChevronDown className="h-4 w-4 shrink-0 text-muted-foreground" /> : <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" />}
          <div className="min-w-0">
            <p className="truncate font-medium">{location.name}</p>
            <p className="truncate text-xs text-muted-foreground">
              {location.positions.length === 0 ? 'Fără poziții' : location.positions.map((p) => p.code).join(', ')}
            </p>
          </div>
        </button>
        <div className="flex shrink-0 items-center gap-2">
          <Badge variant="outline">{location.code}</Badge>
          <Button type="button" variant="ghost" size="icon" onClick={onEdit} aria-label="Editează">
            <Pencil className="h-4 w-4" />
          </Button>
          <Button type="button" variant="ghost" size="icon" className="text-destructive hover:text-destructive" onClick={onDelete} aria-label="Șterge">
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {isExpanded && (
        <div className="space-y-2 border-t bg-muted/30 px-4 py-3">
          <div className="flex flex-wrap gap-2">
            {location.positions.map((position) => (
              <Badge key={position.id} variant="secondary" className="gap-1 pr-1">
                {position.code}
                <button
                  type="button"
                  onClick={() => onDeletePosition(position.id)}
                  aria-label={`Șterge poziția ${position.code}`}
                  className="rounded-full p-0.5 hover:bg-background/60"
                >
                  <X className="h-3 w-3" />
                </button>
              </Badge>
            ))}
            {location.positions.length === 0 && <p className="text-xs text-muted-foreground">Nicio poziție adăugată încă.</p>}
          </div>
          <div className="flex gap-2">
            <Input
              value={newPositionCode}
              onChange={(e) => onNewPositionCodeChange(e.target.value)}
              placeholder="ex. A-04"
              className="h-8 max-w-40"
            />
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!isPositionCodeValid(newPositionCode) || isMutating}
              onClick={onAddPosition}
            >
              <Plus className="h-3.5 w-3.5" />
              Poziție
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}

/** Setări → Locații: the physical yard map (locations + their positions/
 * bays). GET/POST /api/logistics/locations, PUT/DELETE /api/logistics/
 * locations/:id, POST/DELETE /api/logistics/locations/:id/positions (see
 * jarvis/logistics/routes/locations.py). A brand-new company's first GET
 * seeds the three default yards + bays, so this tab is never empty on
 * first load. */
export function SetariLocatii() {
  const queryClient = useQueryClient()
  const { data, isPending, error } = useQuery({
    queryKey: LOCATIONS_QUERY_KEY,
    queryFn: () => logisticsApi.listLocations(),
  })
  const locations = data?.locations ?? []

  const [dialogOpen, setDialogOpen] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [form, setForm] = useState<LocationFormState>(EMPTY_LOCATION_FORM)
  const [deleteTarget, setDeleteTarget] = useState<LogisticsLocation | null>(null)
  const [expandedId, setExpandedId] = useState<number | null>(null)
  const [newPositionCode, setNewPositionCode] = useState('')

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: LOCATIONS_QUERY_KEY })
  }

  const createMutation = useMutation({
    mutationFn: () => logisticsApi.createLocation({ name: form.name.trim(), code: form.code.trim() }),
    onSuccess: () => { invalidate(); toast.success('Locația a fost creată.'); setDialogOpen(false) },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const updateMutation = useMutation({
    mutationFn: (id: number) => logisticsApi.updateLocation(id, { name: form.name.trim() }),
    onSuccess: () => { invalidate(); toast.success('Locația a fost actualizată.'); setDialogOpen(false) },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) => logisticsApi.deleteLocation(id),
    onSuccess: () => { invalidate(); toast.success('Locația a fost ștearsă.'); setDeleteTarget(null) },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const addPositionMutation = useMutation({
    mutationFn: ({ locationId, code }: { locationId: number; code: string }) =>
      logisticsApi.createPosition(locationId, code),
    onSuccess: () => { invalidate(); setNewPositionCode('') },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  const deletePositionMutation = useMutation({
    mutationFn: ({ locationId, positionId }: { locationId: number; positionId: number }) =>
      logisticsApi.deletePosition(locationId, positionId),
    onSuccess: () => invalidate(),
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  function openCreateDialog() {
    setEditingId(null)
    setForm(EMPTY_LOCATION_FORM)
    setDialogOpen(true)
  }
  function openEditDialog(location: LogisticsLocation) {
    setEditingId(location.id)
    setForm({ name: location.name, code: location.code })
    setDialogOpen(true)
  }
  function closeDialog() {
    setDialogOpen(false)
  }
  function handleConfirm() {
    if (!isLocationFormValid(form.name, form.code)) return
    if (editingId != null) updateMutation.mutate(editingId)
    else createMutation.mutate()
  }

  if (error) {
    return <EmptyState icon={<MapPin className="h-8 w-8" />} title="Eroare la încărcare" description={extractErrorMessage(error)} />
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-base font-semibold tracking-tight">Locații</h3>
          <p className="text-sm text-muted-foreground">Harta curții: locații și pozițiile lor</p>
        </div>
        <Button type="button" onClick={openCreateDialog}>
          <Plus className="h-4 w-4" />
          Adaugă
        </Button>
      </div>

      {isPending ? (
        <div className="space-y-2">
          {[0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full rounded-lg" />)}
        </div>
      ) : locations.length === 0 ? (
        <EmptyState icon={<MapPin className="h-8 w-8" />} title="Nicio locație" description="Nu există locații configurate încă." />
      ) : (
        <Card>
          <CardContent className="divide-y p-0">
            {locations.map((location) => (
              <LocationRow
                key={location.id}
                location={location}
                isExpanded={expandedId === location.id}
                newPositionCode={expandedId === location.id ? newPositionCode : ''}
                isMutating={addPositionMutation.isPending}
                onToggleExpand={() => { setExpandedId((prev) => (prev === location.id ? null : location.id)); setNewPositionCode('') }}
                onEdit={() => openEditDialog(location)}
                onDelete={() => setDeleteTarget(location)}
                onNewPositionCodeChange={setNewPositionCode}
                onAddPosition={() => addPositionMutation.mutate({ locationId: location.id, code: newPositionCode.trim() })}
                onDeletePosition={(positionId) => deletePositionMutation.mutate({ locationId: location.id, positionId })}
              />
            ))}
          </CardContent>
        </Card>
      )}

      <LocationDialog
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
            <AlertDialogTitle>Ștergi locația?</AlertDialogTitle>
            <AlertDialogDescription>
              „{deleteTarget?.name}” și toate pozițiile ei vor fi șterse definitiv.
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
