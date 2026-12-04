import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Users, Pencil } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from '@/components/ui/dialog'
import { EmptyState } from '@/components/shared/EmptyState'
import { logisticsApi, PARC_GROUPS, type LogisticsUserRow, type ParcGroup } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'

/** Setări → Utilizatori: the caller's own-company users + role (read-only;
 * logistics never mutates the shared `users` table), PLUS the Parc role-group
 * editor (D6) — Dispo / Logistică / Vânzări / Service membership that drives
 * notifications and who may close which step. Membership IS logistics-owned
 * (logistics_group_members), so it's editable here. */
export function SetariUtilizatori() {
  const { data, isPending, error } = useQuery({
    queryKey: ['logistics', 'users'],
    queryFn: () => logisticsApi.listUsers(),
  })
  const users = data?.users ?? []

  if (error) {
    return <EmptyState icon={<Users className="h-8 w-8" />} title="Eroare la încărcare" description={extractErrorMessage(error)} />
  }

  return (
    <div className="space-y-6">
      <div>
        <h3 className="text-base font-semibold tracking-tight">Utilizatori și roluri</h3>
        <p className="text-sm text-muted-foreground">Membrii companiei cu acces la operațiunile de parc</p>
      </div>

      {isPending ? (
        <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14 w-full rounded-lg" />)}</div>
      ) : users.length === 0 ? (
        <EmptyState icon={<Users className="h-8 w-8" />} title="Niciun utilizator" description="Nu există utilizatori configurați pentru această companie." />
      ) : (
        <Card>
          <CardContent className="divide-y p-0">
            {users.map((user) => (
              <div key={user.id} className="flex items-center justify-between gap-3 px-4 py-3">
                <div className="min-w-0">
                  <p className="truncate font-medium">{user.name}</p>
                  <p className="truncate text-xs text-muted-foreground">{user.email}</p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  {!user.is_active && <Badge variant="outline">Inactiv</Badge>}
                  <Badge variant="secondary">{user.role || 'Fără rol'}</Badge>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <div>
        <h3 className="text-base font-semibold tracking-tight">Grupuri Parc</h3>
        <p className="text-sm text-muted-foreground">
          Cine primește notificările și cine poate închide fiecare pas (Dispo, Logistică, Vânzări, Service)
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        {PARC_GROUPS.map((group) => (
          <GroupCard key={group} group={group} users={users} disabled={isPending} />
        ))}
      </div>
    </div>
  )
}

function GroupCard({ group, users, disabled }: { group: ParcGroup; users: LogisticsUserRow[]; disabled: boolean }) {
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [selected, setSelected] = useState<Set<number>>(new Set())

  const { data } = useQuery({
    queryKey: ['logistics', 'group', group],
    queryFn: () => logisticsApi.getGroupMembers(group),
  })
  const members = data?.members ?? []

  useEffect(() => {
    if (open) setSelected(new Set(members.map((m) => m.user_id)))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const save = useMutation({
    mutationFn: () => logisticsApi.setGroupMembers(group, [...selected]),
    onSuccess: () => {
      toast.success(`Grupul ${group} actualizat`)
      queryClient.invalidateQueries({ queryKey: ['logistics', 'group', group] })
      setOpen(false)
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  const toggle = (id: number) =>
    setSelected((prev) => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n })

  return (
    <Card className="p-4">
      <div className="mb-2 flex items-center justify-between">
        <span className="font-medium">{group}</span>
        <Button variant="ghost" size="sm" disabled={disabled} onClick={() => setOpen(true)}>
          <Pencil className="h-3.5 w-3.5" /> Editează
        </Button>
      </div>
      {members.length === 0 ? (
        <p className="text-xs text-muted-foreground">Niciun membru</p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {members.map((m) => <Badge key={m.id} variant="secondary">{m.name || `#${m.user_id}`}</Badge>)}
        </div>
      )}

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-md max-h-[80vh] overflow-y-auto">
          <DialogHeader><DialogTitle>Membrii grupului {group}</DialogTitle></DialogHeader>
          <div className="space-y-1">
            {users.map((u) => (
              <label key={u.id} className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 hover:bg-muted">
                <Checkbox checked={selected.has(u.id)} onCheckedChange={() => toggle(u.id)} />
                <span className="text-sm">{u.name}</span>
                <span className="text-xs text-muted-foreground">{u.email}</span>
              </label>
            ))}
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setOpen(false)} disabled={save.isPending}>Anulează</Button>
            <Button onClick={() => save.mutate()} disabled={save.isPending}>
              {save.isPending ? 'Se salvează…' : 'Salvează'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  )
}
