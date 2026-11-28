import { useQuery } from '@tanstack/react-query'
import { Radio } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState } from '@/components/shared/EmptyState'
import { logisticsApi } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'
import { formatLastSyncLabel } from './Setari.helpers'

export const SINCRONIZARE_EVENTS_QUERY_KEY = ['logistics', 'intake-events']

function ConnectionRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 py-1.5 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right font-medium">{value}</span>
    </div>
  )
}

/** Setări → Sincronizare: the jarvis-alpha intake connection panel.
 *
 * Only the two browser-facing, `@login_required` endpoints are actually
 * called from here -- `GET /api/logistics/intake/events` (this tab's
 * "Jurnal de actualizări" log) and, via Setari.tsx's page-level button,
 * `POST /api/logistics/intake/simulate`. "Mapare publicată" and "Livrare
 * eveniment" below are display-only: those two paths
 * (`GET /api/logistics/intake/mapping`, `POST /api/logistics/intake/
 * events`) are the shared-secret jarvis-alpha feed surface (see
 * jarvis/logistics/routes/intake.py's `_check_intake_auth`) -- a browser
 * session can never authenticate against them, so this card only shows
 * where they live, never fetches them. */
export function SetariSincronizare() {
  const { data, isPending, error } = useQuery({
    queryKey: SINCRONIZARE_EVENTS_QUERY_KEY,
    queryFn: () => logisticsApi.listIntakeEvents(),
  })
  const events = data?.events ?? []

  return (
    <div className="space-y-4">
      <div>
        <h3 className="text-base font-semibold tracking-tight">Sincronizare</h3>
        <p className="text-sm text-muted-foreground">Conexiunea cu Dispo și evenimentele primite</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Conexiune Dispo</CardTitle>
        </CardHeader>
        <CardContent className="divide-y">
          <ConnectionRow label="Flux" value="jarvis-alpha → JARVIS Parc" />
          <ConnectionRow label="Ultima sincronizare" value={isPending ? <Skeleton className="h-4 w-24" /> : formatLastSyncLabel(events)} />
          <ConnectionRow label="Mapare publicată" value={<code className="text-xs">GET /api/logistics/intake/mapping</code>} />
          <ConnectionRow label="Livrare eveniment" value={<code className="text-xs">POST /api/logistics/intake/events</code>} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm">Jurnal de actualizări</CardTitle>
        </CardHeader>
        <CardContent>
          {error ? (
            <EmptyState icon={<Radio className="h-8 w-8" />} title="Eroare la încărcare" description={extractErrorMessage(error)} className="py-6" />
          ) : isPending ? (
            <div className="space-y-2">
              {[0, 1, 2].map((i) => <Skeleton key={i} className="h-10 w-full" />)}
            </div>
          ) : events.length === 0 ? (
            <p className="py-4 text-sm text-muted-foreground">Niciun eveniment primit.</p>
          ) : (
            <div className="divide-y">
              {events.map((event) => (
                <div key={event.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{event.code}</p>
                    <p className="truncate text-xs text-muted-foreground">{event.order_ref}</p>
                  </div>
                  <Badge variant={event.result === 'ignored' ? 'outline' : 'secondary'} className="shrink-0">
                    {event.result || '—'}
                  </Badge>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
