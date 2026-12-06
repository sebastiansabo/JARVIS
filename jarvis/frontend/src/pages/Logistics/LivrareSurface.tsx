import { useParams } from 'react-router-dom'
import { Truck } from 'lucide-react'

import { PageHeader } from '@/components/shared/PageHeader'
import { EmptyState } from '@/components/shared/EmptyState'
import { useAuthStore } from '@/stores/authStore'
import { LivrareTab } from './components/LivrareTab'

/** Flux 01 D7 — the standalone delivery surface. A Sales user holding only
 * `can_request_delivery` reaches this per-vehicle page (via the link in the
 * Flux-01 delivery notification) and nothing else of Parc: no Kanban, no
 * register, no task moves. The same `GET /api/logistics/vehicles/<id>/delivery`
 * surface the Fișă → Livrare tab uses — request, blockers, accessories,
 * documents — behind `delivery_surface_required`.
 *
 * Without an `:id` (the sidebar landing) it explains the deep-link model —
 * there is deliberately no sales-facing vehicle register to list from. */
export default function LivrareSurface() {
  const { id } = useParams<{ id: string }>()
  const vehicleId = id ? Number(id) : NaN
  // A can_request_delivery-only Sales user gets the Sales actions (canWrite);
  // the Logistică-only controls (canManage) show only if they also hold
  // can_access_logistics (e.g. a logistics user who followed the same link).
  const canManage = !!useAuthStore((s) => s.user?.can_access_logistics)

  if (!Number.isFinite(vehicleId)) {
    return (
      <div className="space-y-4">
        <PageHeader title="Livrare" description="Pregătirea livrării pentru clientul final" />
        <EmptyState
          icon={<Truck className="h-8 w-8" />}
          title="Nicio mașină selectată"
          description="Deschide livrarea unei mașini din linkul primit în notificare. Accesul la listă rămâne la echipa de logistică."
        />
      </div>
    )
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Livrare" description="Pregătirea livrării pentru clientul final" />
      <LivrareTab vehicleId={vehicleId} canWrite canManage={canManage} />
    </div>
  )
}
