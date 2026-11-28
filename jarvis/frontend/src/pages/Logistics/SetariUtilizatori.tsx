import { useQuery } from '@tanstack/react-query'
import { Users } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState } from '@/components/shared/EmptyState'
import { logisticsApi } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'

/** Setări → Utilizatori: a read-only view of the caller's own company's
 * users + role (GET /api/logistics/users -- see jarvis/logistics/routes/
 * users.py). Logistics never owns or mutates `users` (a shared table
 * across modules), so there's no create/edit/delete here on purpose. */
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
    <div className="space-y-4">
      <div>
        <h3 className="text-base font-semibold tracking-tight">Utilizatori și roluri</h3>
        <p className="text-sm text-muted-foreground">Membrii companiei cu acces la operațiunile de parc</p>
      </div>

      {isPending ? (
        <div className="space-y-2">
          {[0, 1, 2].map((i) => <Skeleton key={i} className="h-14 w-full rounded-lg" />)}
        </div>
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
    </div>
  )
}
