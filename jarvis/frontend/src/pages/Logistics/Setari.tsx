import { useSearchParams } from 'react-router-dom'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { Zap } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import { logisticsApi } from '@/api/logistics'
import { extractErrorMessage } from './Parc.helpers'
import { DEFAULT_SETARI_SUB_TAB, isSetariSubTab, SETARI_SUB_TAB_CONFIG, SUB_PARAM, type SetariSubTab } from './Setari.helpers'
import { SetariReguli } from './SetariReguli'
import { SetariSincronizare, SINCRONIZARE_EVENTS_QUERY_KEY } from './SetariSincronizare'
import { SetariStatusuriDispo } from './SetariStatusuriDispo'
import { SetariLocatii } from './SetariLocatii'
import { SetariUtilizatori } from './SetariUtilizatori'
import { SetariChecklisturi } from './SetariChecklisturi'
import { SetariIngrijire } from './SetariIngrijire'

/** Setări tab of the unified Parc workspace (ParcWorkspace.tsx owns the
 * page-level "Parc" title + the Azi/Status/Parc/Calendar/Setări tab bar;
 * this renders only the `setari` tab's own content: its own "Setări"
 * heading, the page-level "Simulează eveniment Dispo" button, and a
 * second-level sub-tab bar for the 6 Setări screens).
 *
 * The active sub-tab lives in its own `?sub=` query param alongside
 * ParcWorkspace's `?tab=setari` (e.g. `?tab=setari&sub=reguli`) -- every
 * write here merges into the existing params rather than clobbering
 * `tab` (same pattern as Parc.tsx's `withTab` helper). */
export function Setari() {
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()

  const rawSub = searchParams.get(SUB_PARAM)
  const sub: SetariSubTab = isSetariSubTab(rawSub) ? rawSub : DEFAULT_SETARI_SUB_TAB

  function setSub(next: string) {
    if (!isSetariSubTab(next)) return
    setSearchParams(
      (prev) => {
        const params = new URLSearchParams(prev)
        params.set(SUB_PARAM, next)
        return params
      },
      { replace: true },
    )
  }

  const simulateMutation = useMutation({
    mutationFn: () => logisticsApi.simulateIntakeEvent(),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: SINCRONIZARE_EVENTS_QUERY_KEY })
      toast.success('Eveniment Dispo simulat cu succes.')
    },
    onError: (err) => toast.error(extractErrorMessage(err)),
  })

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Setări</h2>
          <p className="text-sm text-muted-foreground">Configurarea operațiunilor de parc</p>
        </div>
        <Button
          type="button"
          variant="outline"
          onClick={() => simulateMutation.mutate()}
          disabled={simulateMutation.isPending}
        >
          <Zap className="h-4 w-4" />
          Simulează eveniment Dispo
        </Button>
      </div>

      <Tabs value={sub} onValueChange={setSub}>
        <TabsList>
          {SETARI_SUB_TAB_CONFIG.map(({ value, label }) => (
            <TabsTrigger key={value} value={value}>{label}</TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="reguli">
          <SetariReguli />
        </TabsContent>
        <TabsContent value="sincronizare">
          <SetariSincronizare />
        </TabsContent>
        <TabsContent value="statusuri">
          <SetariStatusuriDispo />
        </TabsContent>
        <TabsContent value="locatii">
          <SetariLocatii />
        </TabsContent>
        <TabsContent value="utilizatori">
          <SetariUtilizatori />
        </TabsContent>
        <TabsContent value="checklisturi">
          <SetariChecklisturi />
        </TabsContent>
        <TabsContent value="ingrijire">
          <SetariIngrijire />
        </TabsContent>
      </Tabs>
    </div>
  )
}
