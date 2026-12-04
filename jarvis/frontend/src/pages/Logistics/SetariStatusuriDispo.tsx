import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ListChecks, AlertTriangle, Plus } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { EmptyState } from '@/components/shared/EmptyState'
import { logisticsApi, type DispoStatusConfig } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'
import { DISPO_ROLE_META, toggleStatusSelection } from './Setari.helpers'

const QUERY_KEY = ['logistics', 'dispo-statuses'] as const

/** Setări → Statusuri Dispo (Task 5c, D1): the configurable inbound. jarvis-alpha
 * publishes its status catalog (via the shared-secret feed); an admin maps the
 * published statuses to the three roles here. NO status is hardcoded and NO
 * role is pre-selected — until an admin maps a trigger, no car enters from a
 * `Status Dispo` event (the empty-state note says so). A status still mapped
 * but no longer in the catalog is flagged. */
export function SetariStatusuriDispo() {
  const { data, isPending, error } = useQuery({
    queryKey: QUERY_KEY,
    queryFn: () => logisticsApi.getDispoStatuses(),
  })

  if (error) {
    return <EmptyState icon={<ListChecks className="h-8 w-8" />} title="Eroare la încărcare" description={extractErrorMessage(error)} />
  }

  const config: DispoStatusConfig | undefined = data

  return (
    <div className="space-y-6">
      <div>
        <h3 className="text-base font-semibold tracking-tight">Statusuri Dispo</h3>
        <p className="text-sm text-muted-foreground">
          Alege ce status din Dispo declanșează fiecare rol. Catalogul este publicat automat de Dispo (jarvis-alpha).
        </p>
      </div>

      {isPending || !config ? (
        <div className="space-y-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28 w-full rounded-lg" />)}</div>
      ) : (
        <>
          {config.catalog.length === 0 && (
            <div className="flex items-start gap-2 rounded-lg border border-dashed bg-muted/40 p-3 text-sm text-muted-foreground">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-500" />
              <span>
                Catalogul de statusuri nu a fost încă primit de la Dispo. Până atunci poți introduce manual
                statusurile pe care le mapezi mai jos. Nicio mașină nu intră din evenimente <em>Status Dispo</em> cât
                timp niciun status nu e mapat pe <strong>Intrare în flux</strong>.
              </span>
            </div>
          )}

          {config.missing_in_dispo.length > 0 && (
            <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-sm text-amber-700 dark:text-amber-500">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>
                Statusuri mapate care nu mai apar în catalogul Dispo: {config.missing_in_dispo.join(', ')}. Verifică
                dacă au fost redenumite în Dispo.
              </span>
            </div>
          )}

          <div className="space-y-3">
            {DISPO_ROLE_META.map((meta) => (
              <RoleCard key={meta.role} meta={meta} config={config} />
            ))}
          </div>
        </>
      )}
    </div>
  )
}

function RoleCard({
  meta,
  config,
}: {
  meta: (typeof DISPO_ROLE_META)[number]
  config: DispoStatusConfig
}) {
  const queryClient = useQueryClient()
  const current = config.status_map[meta.role] ?? []
  const [selected, setSelected] = useState<string[]>(current)
  const [manual, setManual] = useState('')

  const dirty =
    selected.length !== current.length || selected.some((s) => !current.includes(s))

  const save = useMutation({
    mutationFn: () => logisticsApi.setDispoStatusMap(meta.role, selected),
    onSuccess: (updated) => {
      toast.success(`Statusuri „${meta.label}" actualizate`)
      queryClient.setQueryData(QUERY_KEY, updated)
    },
    onError: (e) => toast.error(extractErrorMessage(e)),
  })

  // The catalog plus any already-mapped / manually-added status not in it, so a
  // manual entry (or a status that fell out of the catalog) stays selectable.
  const options = Array.from(new Set([...config.catalog, ...selected]))

  const toggle = (status: string) => setSelected((prev) => toggleStatusSelection(prev, status))
  const addManual = () => {
    const value = manual.trim()
    if (!value) return
    setSelected((prev) => (prev.includes(value) ? prev : [...prev, value]))
    setManual('')
  }

  return (
    <Card>
      <CardContent className="space-y-3 p-4">
        <div>
          <div className="flex items-center justify-between gap-2">
            <span className="font-medium">{meta.label}</span>
            <Badge variant="outline" className="font-mono text-[11px]">{meta.role}</Badge>
          </div>
          <p className="text-xs text-muted-foreground">{meta.description}</p>
        </div>

        {options.length === 0 ? (
          <p className="text-xs text-muted-foreground">Niciun status disponibil încă — adaugă manual mai jos.</p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {options.map((status) => {
              const missing = !config.catalog.includes(status)
              return (
                <label
                  key={status}
                  className="flex cursor-pointer items-center gap-2 rounded-md border px-2.5 py-1.5 text-sm hover:bg-muted"
                >
                  <Checkbox checked={selected.includes(status)} onCheckedChange={() => toggle(status)} />
                  <span>{status}</span>
                  {missing && (
                    <span className="text-[11px] text-amber-600 dark:text-amber-500">(lipsă în catalog)</span>
                  )}
                </label>
              )
            })}
          </div>
        )}

        <div className="flex items-center gap-2">
          <Input
            value={manual}
            onChange={(e) => setManual(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addManual() } }}
            placeholder="Adaugă manual un status…"
            className="h-8 max-w-xs"
          />
          <Button type="button" variant="ghost" size="sm" onClick={addManual} disabled={!manual.trim()}>
            <Plus className="h-3.5 w-3.5" /> Adaugă
          </Button>
          <div className="ml-auto">
            <Button size="sm" onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
              {save.isPending ? 'Se salvează…' : 'Salvează'}
            </Button>
          </div>
        </div>
      </CardContent>
    </Card>
  )
}
