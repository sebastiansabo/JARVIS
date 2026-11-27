import { Sun } from 'lucide-react'
import { EmptyState } from '@/components/shared/EmptyState'

/** Stub for the Parc workspace's "Azi" tab (today's operational snapshot --
 * tasks due today, alerts, priorities). A later task fills this in; for now
 * it's just a titled section with a muted placeholder so the tab isn't
 * blank. */
export function Azi() {
  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold tracking-tight">Azi</h2>
      <EmptyState
        icon={<Sun className="h-8 w-8" />}
        title="În curând"
        description="Vederea zilei curente (sarcini, alerte, priorități) vine într-o fază următoare."
      />
    </div>
  )
}
