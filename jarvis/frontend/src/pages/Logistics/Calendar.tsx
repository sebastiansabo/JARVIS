import { CalendarDays } from 'lucide-react'
import { EmptyState } from '@/components/shared/EmptyState'

/** Stub for the Parc workspace's "Calendar" tab (scheduled intake/delivery
 * dates, ETAs). A later task fills this in; for now it's just a titled
 * section with a muted placeholder so the tab isn't blank. */
export function ParcCalendar() {
  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold tracking-tight">Calendar</h2>
      <EmptyState
        icon={<CalendarDays className="h-8 w-8" />}
        title="În curând"
        description="Calendarul cu sosiri, predări și termene vine într-o fază următoare."
      />
    </div>
  )
}
