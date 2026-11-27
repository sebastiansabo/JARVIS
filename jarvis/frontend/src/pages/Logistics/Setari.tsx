import { Settings } from 'lucide-react'
import { EmptyState } from '@/components/shared/EmptyState'

/** Stub for the Parc workspace's "Setări" tab (workspace configuration --
 * stages, destinations, locations). A later task fills this in; for now
 * it's just a titled section with a muted placeholder so the tab isn't
 * blank. */
export function Setari() {
  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold tracking-tight">Setări</h2>
      <EmptyState
        icon={<Settings className="h-8 w-8" />}
        title="În curând"
        description="Configurarea workspace-ului Parc (etape, destinații, locații) vine într-o fază următoare."
      />
    </div>
  )
}
