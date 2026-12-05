import { lazy, Suspense } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import Layout from './components/Layout'
import { SpotlightProvider } from '@/components/happy/SpotlightProvider'
import { UpdateBanner } from '@/components/UpdateBanner'
import { Skeleton } from '@/components/ui/skeleton'
import { useAuthStore } from '@/stores/authStore'
import { useIsMobile } from '@/hooks/useMediaQuery'
import type { User } from './types'

const Dashboard = lazy(() => import('./pages/Dashboard'))
const Settings = lazy(() => import('./pages/Settings'))
const Profile = lazy(() => import('./pages/Profile'))
const Accounting = lazy(() => import('./pages/Accounting'))
const AddInvoice = lazy(() => import('./pages/Accounting/AddInvoice'))
const BulkUpload = lazy(() => import('./pages/Accounting/BulkUpload'))
const Hr = lazy(() => import('./pages/Hr'))
const Evaluations = lazy(() => import('./pages/Evaluations'))
const Statements = lazy(() => import('./pages/Statements'))
const EFactura = lazy(() => import('./pages/EFactura'))
const Approvals = lazy(() => import('./pages/Approvals'))
const Marketing = lazy(() => import('./pages/Marketing'))
const MarketingEvents = lazy(() => import('./pages/Marketing/Events'))
const MarketingSimulator = lazy(() => import('./pages/Marketing/CampaignSimulator'))
const MarketingCalendar = lazy(() => import('./pages/Marketing/CalendarPage'))
const MarketingDashboard = lazy(() => import('./pages/Marketing/DashboardPage'))
const MarketingTdBooking = lazy(() => import('./pages/Marketing/TdBookingAdmin'))
const ProjectDetail = lazy(() => import('./pages/Marketing/ProjectDetail'))
const Bilant = lazy(() => import('./pages/Accounting/Bilant'))
const BilantDetail = lazy(() => import('./pages/Accounting/Bilant/BilantDetail'))
const TemplateEditor = lazy(() => import('./pages/Accounting/Bilant/TemplateEditor'))
const Facturare = lazy(() => import('./pages/Accounting/Facturare'))
const Controlling = lazy(() => import('./pages/Accounting/Controlling'))
const MarjaReport = lazy(() => import('./pages/Accounting/Controlling/MarjaReport'))
const VoucherTracking = lazy(() => import('./pages/Accounting/Vouchers'))
const VoucherNew = lazy(() => import('./pages/Accounting/Vouchers/NewVoucher'))
const VoucherRedeem = lazy(() => import('./pages/Accounting/Vouchers/RedeemScan'))
const Procesare = lazy(() => import('./pages/Accounting/Procesare'))
const CostCenters = lazy(() => import('./pages/Accounting/CostCenters'))
const AiAgent = lazy(() => import('./pages/AiAgent/AiAgent'))
const Crm = lazy(() => import('./pages/Crm'))
const CrmClientProfile = lazy(() => import('./pages/Crm/ClientProfile'))
const FieldSales = lazy(() => import('./pages/FieldSales'))
const RoutePlanner = lazy(() => import('./pages/FieldSales/RoutePlanner'))
const Forms = lazy(() => import('./pages/Forms'))
const FormDetail = lazy(() => import('./pages/Forms/FormDetail'))
const FormBuilder = lazy(() => import('./pages/Forms/FormBuilder'))
const PublicForm = lazy(() => import('./pages/Public/PublicForm'))
const PublicTdBooking = lazy(() => import('./pages/Public/PublicTdBooking'))
const TdConfirm = lazy(() => import('./pages/Public/TdConfirm'))
const TdCancel = lazy(() => import('./pages/Public/TdCancel'))
const VoucherPortal = lazy(() => import('./pages/Public/VoucherPortal'))
const Dms = lazy(() => import('./pages/Dms'))
const DmsDocumentDetail = lazy(() => import('./pages/Dms/DocumentDetail'))
const SuppliersPage = lazy(() => import('./pages/Dms/SuppliersPage'))
const SupplierProfile = lazy(() => import('./pages/Dms/SupplierProfile'))
const MobileCheckin = lazy(() => import('./pages/MobileCheckin'))
const DownloadApp = lazy(() => import('./pages/DownloadApp'))
const Digest = lazy(() => import('./pages/Digest'))
const CarPark = lazy(() => import('./pages/CarPark'))
const CarParkDispo = lazy(() => import('./pages/CarPark/Dispo'))
const CarParkDetail = lazy(() => import('./pages/CarPark/Detail'))
const CarParkVehicleForm = lazy(() => import('./pages/CarPark/VehicleForm'))
const CarParkPricingRules = lazy(() => import('./pages/CarPark/PricingRules'))
const CarParkPromotions = lazy(() => import('./pages/CarPark/Promotions'))
const CarParkDashboard = lazy(() => import('./pages/CarPark/Dashboard'))
const Ticketing = lazy(() => import('./pages/Ticketing'))
const TicketDetail = lazy(() => import('./pages/Ticketing/TicketDetail'))
const BuyBack = lazy(() => import('./pages/BuyBack'))
const BuyBackForm = lazy(() => import('./pages/BuyBack/BuyBackForm'))
const BuyBackDetail = lazy(() => import('./pages/BuyBack/BuyBackDetail'))
const FoiParcurs = lazy(() => import('./pages/FoiParcurs'))
const TestDriveForm = lazy(() => import('./pages/FoiParcurs/TestDriveForm'))
const InternalSessionForm = lazy(() => import('./pages/FoiParcurs/InternalSessionForm'))
const TestDriveReturn = lazy(() => import('./pages/FoiParcurs/TestDriveReturn'))
const ServiceCatalog = lazy(() => import('./pages/Service/Catalog'))
const ParcWorkspace = lazy(() => import('./pages/Logistics/ParcWorkspace'))
const ParcVehicleDetail = lazy(() => import('./pages/Logistics/VehicleDetail'))
const LivrareSurface = lazy(() => import('./pages/Logistics/LivrareSurface'))
const Hub = lazy(() => import('./pages/Hub'))
const HappyBoard = lazy(() => import('./pages/HappyBoard'))
const HappyTransparency = lazy(() => import('./pages/Happy/Transparency'))
const AcorduriPage = lazy(() => import('./pages/Consents/AcorduriPage'))
const AcordViewer = lazy(() => import('./pages/Consents/AcordViewer'))

function PageLoader() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-4 w-96" />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 mt-6">
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
      </div>
    </div>
  )
}

function SuspensePage({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<PageLoader />}>{children}</Suspense>
}

/** Route-level permission guard. Checks a boolean flag on the User object.
 *  If the user doesn't have the flag, renders an access-denied message.
 *  If the user object hasn't loaded yet (isLoading), renders a skeleton. */
const AccessDenied = () => (
  <div className="flex flex-col items-center justify-center h-[60vh] gap-3 text-center px-4">
    <div className="rounded-full bg-muted p-4">
      <svg className="h-8 w-8 text-muted-foreground" fill="none" viewBox="0 0 24 24" stroke="currentColor">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
          d="M12 9v3.75m-9.303 3.376c-.866 1.5.217 3.374 1.948 3.374h14.71c1.73 0 2.813-1.874 1.948-3.374L13.949 3.378c-.866-1.5-3.032-1.5-3.898 0L2.697 16.126zM12 15.75h.007v.008H12v-.008z" />
      </svg>
    </div>
    <div className="space-y-1">
      <p className="font-semibold text-foreground">Access Denied</p>
      <p className="text-sm text-muted-foreground max-w-xs">
        You don't have permission to access this module. Contact your administrator to request access.
      </p>
    </div>
  </div>
)

function Guard({ flag, children }: { flag: keyof User; children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user)
  const isLoading = useAuthStore((s) => s.isLoading)

  if (isLoading) return <PageLoader />
  if (!user?.[flag]) return <AccessDenied />

  return <>{children}</>
}

/** Gate by ANY of several top-level flags — the route opens if the user holds
 * at least one. Used by the Flux-01 delivery surface (D7): reachable by a full
 * logistics user OR a Sales user with only can_request_delivery. */
function GuardAny({ flags, children }: { flags: (keyof User)[]; children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user)
  const isLoading = useAuthStore((s) => s.isLoading)

  if (isLoading) return <PageLoader />
  if (!flags.some((flag) => user?.[flag])) return <AccessDenied />

  return <>{children}</>
}

/** Gate by a V2 permission key ("module.entity.action") from the user.permissions map. */
function V2Guard({ permKey, children }: { permKey: string; children: React.ReactNode }) {
  const user = useAuthStore((s) => s.user)
  const isLoading = useAuthStore((s) => s.isLoading)

  if (isLoading) return <PageLoader />
  // If permissions map not yet loaded, allow (will refresh on auth); any falsy value = deny
  if (user?.permissions && !user.permissions[permKey]) return <AccessDenied />

  return <>{children}</>
}

/** Redirect /app to hub for Viewers, dashboard for everyone else.
 *  Mobile-browser logins land on the Hub (the mobile-first view) for every role.
 *  Targets are ABSOLUTE: this also backs the `/app/*` catch-all, where a relative
 *  target would resolve against the (unmatched, possibly deep) splat pathname and
 *  append endlessly — an infinite history.replaceState() loop. */
export function DefaultRedirect() {
  const user = useAuthStore((s) => s.user)
  const isLoading = useAuthStore((s) => s.isLoading)
  const isMobile = useIsMobile()
  if (isLoading) return <PageLoader />
  if (isMobile) {
    return <Navigate to="/app/hub" replace />
  }
  if (user?.role_name === 'Viewer') {
    return <Navigate to="/app/hub" replace />
  }
  if (user && !user.can_access_dashboard) {
    return <Navigate to="/app/profile" replace />
  }
  return <Navigate to="/app/dashboard" replace />
}

/** Show Dashboard if user has access, otherwise redirect to hub/profile (not Access Denied). */
function DashboardOrRedirect() {
  const user = useAuthStore((s) => s.user)
  const isLoading = useAuthStore((s) => s.isLoading)
  if (isLoading) return <PageLoader />
  if (user?.role_name === 'Viewer') {
    return <Navigate to="/app/hub" replace />
  }
  if (user && !user.can_access_dashboard) {
    return <Navigate to="/app/profile" replace />
  }
  return <SuspensePage><Dashboard /></SuspensePage>
}

export default function App() {
  return (
    <>
      <UpdateBanner />
      <Routes>
      {/* Root redirect */}
      <Route path="/" element={<Navigate to="/app" replace />} />

      {/* Public form — no auth, no layout */}
      <Route path="/f/:slug" element={<SuspensePage><PublicForm /></SuspensePage>} />

      {/* Public test-drive booking — no auth, no layout. Specific routes first. */}
      <Route path="/td/confirm" element={<SuspensePage><TdConfirm /></SuspensePage>} />
      <Route path="/td/cancel" element={<SuspensePage><TdCancel /></SuspensePage>} />
      <Route path="/td/:slug" element={<SuspensePage><PublicTdBooking /></SuspensePage>} />

      <Route path="/app" element={<><Layout /><SpotlightProvider /></>}>
        <Route index element={<DefaultRedirect />} />
        <Route path="dashboard" element={<DashboardOrRedirect />} />
        <Route path="profile" element={<SuspensePage><Profile /></SuspensePage>} />
        <Route path="hub" element={<SuspensePage><Hub /></SuspensePage>} />

        {/* Happy Board — admin console, gated on settings access */}
        <Route path="happy/board" element={<V2Guard permKey="happy.campaigns.view"><SuspensePage><HappyBoard /></SuspensePage></V2Guard>} />
        {/* Happy transparency notice — login-gated, visible to every employee */}
        <Route path="happy/transparenta" element={<SuspensePage><HappyTransparency /></SuspensePage>} />

        {/* Accounting — requires can_access_accounting */}
        <Route path="accounting" element={<Guard flag="can_access_accounting"><SuspensePage><Accounting /></SuspensePage></Guard>} />
        <Route path="accounting/add" element={<Guard flag="can_access_accounting"><SuspensePage><AddInvoice /></SuspensePage></Guard>} />
        <Route path="accounting/bulk-upload" element={<Guard flag="can_access_accounting"><SuspensePage><BulkUpload /></SuspensePage></Guard>} />
        <Route path="accounting/bilant" element={<Guard flag="can_access_accounting"><SuspensePage><Bilant /></SuspensePage></Guard>} />
        <Route path="accounting/bilant/:generationId" element={<Guard flag="can_access_accounting"><SuspensePage><BilantDetail /></SuspensePage></Guard>} />
        <Route path="accounting/bilant/templates/:templateId" element={<Guard flag="can_access_accounting"><SuspensePage><TemplateEditor /></SuspensePage></Guard>} />
        <Route path="accounting/facturare" element={<Guard flag="can_access_accounting"><SuspensePage><Facturare /></SuspensePage></Guard>} />
        <Route path="accounting/controlling" element={<Guard flag="can_access_accounting"><V2Guard permKey="controlling.bab.view"><SuspensePage><Controlling /></SuspensePage></V2Guard></Guard>} />
        <Route path="accounting/controlling/:uploadId" element={<Guard flag="can_access_accounting"><V2Guard permKey="controlling.bab.view"><SuspensePage><MarjaReport /></SuspensePage></V2Guard></Guard>} />
        <Route path="accounting/vouchers" element={<Guard flag="can_access_accounting"><V2Guard permKey="vouchers.accounting.view"><SuspensePage><VoucherTracking /></SuspensePage></V2Guard></Guard>} />
        <Route path="accounting/vouchers/new" element={<V2Guard permKey="vouchers.form.view"><SuspensePage><VoucherNew /></SuspensePage></V2Guard>} />
        <Route path="accounting/vouchers/redeem" element={<V2Guard permKey="vouchers.accounting.redeem"><SuspensePage><VoucherRedeem /></SuspensePage></V2Guard>} />
        <Route path="accounting/procesare" element={<Guard flag="can_access_accounting"><V2Guard permKey="suppliers.master.view"><SuspensePage><Procesare /></SuspensePage></V2Guard></Guard>} />
        <Route path="accounting/cost-centers" element={<Guard flag="can_access_accounting"><SuspensePage><CostCenters /></SuspensePage></Guard>} />
        <Route path="voucher" element={<V2Guard permKey="vouchers.form.view"><SuspensePage><VoucherPortal /></SuspensePage></V2Guard>} />
        <Route path="voucher/:code" element={<V2Guard permKey="vouchers.form.view"><SuspensePage><VoucherPortal /></SuspensePage></V2Guard>} />

        {/* HR — requires can_access_hr */}
        <Route path="hr/*" element={<Guard flag="can_access_hr"><SuspensePage><Hr /></SuspensePage></Guard>} />
        <Route path="evaluations/*" element={<SuspensePage><Evaluations /></SuspensePage>} />

        {/* Statements — requires can_access_statements */}
        <Route path="statements/*" element={<Guard flag="can_access_statements"><SuspensePage><Statements /></SuspensePage></Guard>} />

        {/* e-Factura — requires can_access_efactura */}
        <Route path="efactura/*" element={<Guard flag="can_access_efactura"><SuspensePage><EFactura /></SuspensePage></Guard>} />

        {/* Settings — requires can_access_settings */}
        <Route path="settings/*" element={<Guard flag="can_access_settings"><SuspensePage><Settings /></SuspensePage></Guard>} />

        {/* CRM — requires can_access_crm */}
        <Route path="sales/crm" element={<Guard flag="can_access_crm"><SuspensePage><Crm /></SuspensePage></Guard>} />
        <Route path="sales/crm/clients/:clientId" element={<Guard flag="can_access_crm"><SuspensePage><CrmClientProfile /></SuspensePage></Guard>} />
        <Route path="sales/field-sales" element={<Guard flag="can_access_field_sales"><SuspensePage><FieldSales /></SuspensePage></Guard>} />
        <Route path="sales/field-sales/route-planner" element={<Guard flag="can_access_field_sales"><SuspensePage><RoutePlanner /></SuspensePage></Guard>} />

        {/* Approvals — requires can_access_approvals */}
        <Route path="approvals" element={<Guard flag="can_access_approvals"><SuspensePage><Approvals /></SuspensePage></Guard>} />

        {/* Marketing — requires can_access_marketing */}
        <Route path="marketing" element={<Guard flag="can_access_marketing"><SuspensePage><Marketing /></SuspensePage></Guard>} />
        <Route path="marketing/dashboard" element={<Guard flag="can_access_marketing"><SuspensePage><MarketingDashboard /></SuspensePage></Guard>} />
        <Route path="marketing/calendar" element={<Guard flag="can_access_marketing"><SuspensePage><MarketingCalendar /></SuspensePage></Guard>} />
        <Route path="marketing/simulator" element={<Guard flag="can_access_marketing"><V2Guard permKey="marketing.simulator.view"><SuspensePage><MarketingSimulator /></SuspensePage></V2Guard></Guard>} />
        <Route path="marketing/events/*" element={<Guard flag="can_access_marketing"><SuspensePage><MarketingEvents /></SuspensePage></Guard>} />
        <Route path="marketing/evenimente-td" element={<Guard flag="can_access_marketing"><SuspensePage><MarketingTdBooking /></SuspensePage></Guard>} />
        <Route path="marketing/projects/:projectId" element={<Guard flag="can_access_marketing"><SuspensePage><ProjectDetail /></SuspensePage></Guard>} />

        {/* Forms — requires can_access_forms */}
        <Route path="forms" element={<Guard flag="can_access_forms"><SuspensePage><Forms /></SuspensePage></Guard>} />
        <Route path="forms/:formId" element={<Guard flag="can_access_forms"><SuspensePage><FormDetail /></SuspensePage></Guard>} />
        <Route path="forms/builder" element={<Guard flag="can_access_forms"><SuspensePage><FormBuilder /></SuspensePage></Guard>} />
        <Route path="forms/builder/:formId" element={<Guard flag="can_access_forms"><SuspensePage><FormBuilder /></SuspensePage></Guard>} />

        {/* DMS — requires can_access_dms */}
        <Route path="dms" element={<Guard flag="can_access_dms"><SuspensePage><Dms /></SuspensePage></Guard>} />
        <Route path="dms/documents/:documentId" element={<Guard flag="can_access_dms"><SuspensePage><DmsDocumentDetail /></SuspensePage></Guard>} />
        <Route path="dms/suppliers" element={<Guard flag="can_access_dms"><SuspensePage><SuppliersPage /></SuspensePage></Guard>} />
        <Route path="dms/suppliers/:supplierId" element={<Guard flag="can_access_dms"><SuspensePage><SupplierProfile /></SuspensePage></Guard>} />

        {/* CarPark — requires can_access_carpark */}
        <Route path="carpark" element={<Guard flag="can_access_carpark"><SuspensePage><CarPark /></SuspensePage></Guard>} />
        <Route path="carpark/new" element={<Guard flag="can_edit_carpark"><SuspensePage><CarParkVehicleForm /></SuspensePage></Guard>} />
        <Route path="carpark/dispo" element={<Guard flag="can_access_carpark"><SuspensePage><CarParkDispo /></SuspensePage></Guard>} />
        <Route path="carpark/:vehicleId" element={<Guard flag="can_access_carpark"><SuspensePage><CarParkDetail /></SuspensePage></Guard>} />
        <Route path="carpark/:vehicleId/edit" element={<Guard flag="can_edit_carpark"><SuspensePage><CarParkVehicleForm /></SuspensePage></Guard>} />
        <Route path="carpark/pricing-rules" element={<Guard flag="can_access_carpark"><SuspensePage><CarParkPricingRules /></SuspensePage></Guard>} />
        <Route path="carpark/promotions" element={<Guard flag="can_access_carpark"><SuspensePage><CarParkPromotions /></SuspensePage></Guard>} />
        <Route path="carpark/dashboard" element={<Guard flag="can_access_carpark"><SuspensePage><CarParkDashboard /></SuspensePage></Guard>} />

        {/* Foi de Parcurs — requires can_access_carpark */}
        <Route path="foi-parcurs" element={<Guard flag="can_access_carpark"><SuspensePage><FoiParcurs /></SuspensePage></Guard>} />
        <Route path="foi-parcurs/test-drive" element={<Guard flag="can_access_carpark"><SuspensePage><TestDriveForm /></SuspensePage></Guard>} />
        <Route path="foi-parcurs/internal" element={<Guard flag="can_access_carpark"><SuspensePage><InternalSessionForm /></SuspensePage></Guard>} />
        <Route path="foi-parcurs/test-drive/:id/return" element={<Guard flag="can_access_carpark"><SuspensePage><TestDriveReturn /></SuspensePage></Guard>} />

        {/* BuyBack — requires can_access_buyback */}
        <Route path="buyback" element={<Guard flag="can_access_buyback"><SuspensePage><BuyBack /></SuspensePage></Guard>} />
        <Route path="buyback/new" element={<Guard flag="can_access_buyback"><SuspensePage><BuyBackForm /></SuspensePage></Guard>} />
        <Route path="buyback/:id/edit" element={<Guard flag="can_access_buyback"><SuspensePage><BuyBackForm /></SuspensePage></Guard>} />
        <Route path="buyback/:id" element={<Guard flag="can_access_buyback"><SuspensePage><BuyBackDetail /></SuspensePage></Guard>} />

        {/* Service Catalog */}
        <Route path="service/catalog" element={<SuspensePage><ServiceCatalog /></SuspensePage>} />

        {/* JARVIS Parc (logistics) -- nested under Service in the sidebar.
            One workspace page with a 5-tab layout (Azi/Status/Parc/Calendar/
            Setări, ?tab= in the URL; replaces the former separate
            /app/logistics + /app/logistics/kanban pages). Requires
            can_access_logistics, which defaults to the same value as
            can_access_carpark for every role (see schema_logistics.py). */}
        <Route path="service/parc" element={<Guard flag="can_access_logistics"><SuspensePage><ParcWorkspace /></SuspensePage></Guard>} />
        <Route path="service/parc/:id" element={<Guard flag="can_access_logistics"><SuspensePage><ParcVehicleDetail /></SuspensePage></Guard>} />
        {/* Flux 01 D7: the Sales-only delivery surface — reachable with
            can_access_logistics OR can_request_delivery, and nothing else of Parc. */}
        <Route path="livrare" element={<GuardAny flags={['can_access_logistics', 'can_request_delivery']}><SuspensePage><LivrareSurface /></SuspensePage></GuardAny>} />
        <Route path="livrare/:id" element={<GuardAny flags={['can_access_logistics', 'can_request_delivery']}><SuspensePage><LivrareSurface /></SuspensePage></GuardAny>} />

        {/* Old logistics URLs -- redirect so stale links/bookmarks don't 404. */}
        <Route path="logistics" element={<Navigate to="/app/service/parc" replace />} />
        <Route path="logistics/kanban" element={<Navigate to="/app/service/parc" replace />} />

        {/* AI Agent — requires can_access_ai_agent */}
        <Route path="ai-agent" element={<Guard flag="can_access_ai_agent"><SuspensePage><AiAgent /></SuspensePage></Guard>} />

        {/* Ticketing — open to all authenticated users */}
        <Route path="ticketing" element={<SuspensePage><Ticketing /></SuspensePage>} />
        <Route path="ticketing/:ticketId" element={<SuspensePage><TicketDetail /></SuspensePage>} />

        {/* Chat (formerly Digest) — open to all authenticated users */}
        <Route path="chat" element={<SuspensePage><Digest /></SuspensePage>} />
        <Route path="digest" element={<Navigate to="/app/chat" replace />} />

        {/* Open-access modules — all authenticated users */}
        <Route path="mobile-checkin" element={<SuspensePage><MobileCheckin /></SuspensePage>} />
        <Route path="download" element={<SuspensePage><DownloadApp /></SuspensePage>} />

        {/* Acorduri — read-only re-read of signed consent documents, open to all authenticated users */}
        <Route path="acorduri" element={<SuspensePage><AcorduriPage /></SuspensePage>} />
        <Route path="acord/:docKey" element={<SuspensePage><AcordViewer /></SuspensePage>} />

        <Route path="*" element={<DefaultRedirect />} />
      </Route>
      </Routes>
    </>
  )
}
