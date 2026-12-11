import React, { useState, useCallback, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate, useSearchParams, Link } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  FileText,
  Plus,
  Route,
  Search,
  UserPlus,
  CalendarDays,
  BarChart3,
  Building2,
  Check,
  ArrowUpDown,
  Trash2,
  RotateCcw,
  Archive,
  Lock,
  Car,
  Pencil,
  X,
  XIcon,
  SlidersHorizontal,
  Filter,
  Columns3,
  Settings,
  Save,
  Sparkles,
  MapPin,
  ChevronDown,
  ChevronRight,
  Download,
  FileSpreadsheet,
  FileArchive,
  PlayCircle,
  Loader2,
  AlertTriangle,
  Clock,
  History,
  ArrowLeftRight,
  Paperclip,
  LockOpen,
} from 'lucide-react'
import { EmptyState } from '@/components/shared/EmptyState'
import { TableSkeleton } from '@/components/shared/TableSkeleton'
import LockVehicleDialog from './LockVehicleDialog'
import ArchiveVehicleDialog from './ArchiveVehicleDialog'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuCheckboxItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
} from '@/components/ui/dropdown-menu'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { useIsMobile } from '@/hooks/useMediaQuery'
import SignatureCanvas from '@/components/shared/SignatureCanvas'
import { DriverLicenseSection } from './CreateClientPanel'
import { SearchInput } from '@/components/shared/SearchInput'
import { useAuthStore } from '@/stores/authStore'
import { foiParcursApi, type StoredRouteSheet, type RouteSheetAlimentare, type RouteSheetEvent, type RouteSheetFile } from '@/api/foiParcurs'
import { hrApi } from '@/api/hr'
import {
  fuelUnit,
  usesFuelTank,
  usesBattery,
  type FoiContract,
  type FpVehicle,
} from '@/types/foiParcurs'
import { VehicleOdometerHistory } from './VehicleOdometerHistory'
import { VehicleLockHistory } from './VehicleLockHistory'
import SessionTypeChooser from './SessionTypeChooser'
import { sessionStatus, type SessionStatusKey } from './sessionStatus'
import { clientCell } from './sessionParty'
import { sessionActualKm, sessionEstimatedKm } from './distance'
import { sessionAnomalies, driveDate } from './anomalies'
import { withGaps, sheetKmSpan, type GapRow } from './gaps'
import { buildEventGapContract, periodFromISODate } from './gapEvent'
import { PersonPicker } from './PersonPicker'
import { resolveScop } from './scop'
import CorrectSessionDialog, { type CorrectionPayload } from './CorrectSessionDialog'
import ExtendSessionDialog from './ExtendSessionDialog'
import InternalStartDialog from './InternalStartDialog'
import SessionHistoryModal from './SessionHistoryModal'
import { fmtDuration } from './duration'
import ModifiedBadge from './ModifiedBadge'
import { toast } from 'sonner'
import { naiveDate } from '@/lib/naiveDate'
import { sessionPeriod, showInternalForSheet } from './routeSheetScope'
import { cn } from '@/lib/utils'
import { CalendarTab } from './CalendarTab'
import { ReportsTab } from './ReportsTab'
import DriveTypeToggle from './DriveTypeToggle'
import { formatRoPlate, isValidRoPlate } from './plateFormat'
import { vehicleHealth, type Gravity, type HealthTag } from '../Hub/vehicleHealth'
import ContractConfigSection from './ContractConfigSection'
import RentalTariffsSection from './RentalTariffsSection'
import { DOC_TYPE_LABELS, contextFromSearch, type DocType } from './documentType'
import DocTypeSelect from './DocTypeSelect'

/** Truncate a display name to `max` chars with an ellipsis; the full value stays
 *  available in the cell's title tooltip. */
const truncName = (s: string, max = 20) => (s.length > max ? s.slice(0, max) + '…' : s)

// Client column: leads with the person who drives (Client = Driver). For a
// company booking that's the driver contact, with the company on a secondary
// line; internal logs show the driving user. See clientCell().
function ClientCellContent({ c, hideCompany }: { c: Parameters<typeof clientCell>[0]; hideCompany?: boolean }) {
  const cc = clientCell(c)
  if (cc.primary === '—') return <span className="text-muted-foreground text-xs">—</span>
  return (
    <div className="leading-tight">
      <span className="font-medium text-sm" title={cc.primary}>{truncName(cc.primary)}</span>
      {/* Company sub-line — suppressed where a dedicated "Companie client" column
          already carries it (avoids showing the company twice). */}
      {!hideCompany && cc.secondary && <div className="text-muted-foreground text-[11px]" title={cc.secondary}>{truncName(cc.secondary)}</div>}
    </div>
  )
}

// The company behind a booking, for the "Companie client" column: the company
// client itself (clientCell.secondary), else the person's employer field.
function clientCompanyCell(c: Parameters<typeof clientCell>[0]): string {
  return clientCell(c).secondary || c.client_company || '—'
}

/** useState backed by localStorage — survives a page refresh. */
function usePersistentState<T>(key: string, initial: T) {
  const [state, setState] = useState<T>(() => {
    try {
      const s = localStorage.getItem(key)
      return s != null ? (JSON.parse(s) as T) : initial
    } catch {
      return initial
    }
  })
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(state))
    } catch {
      /* ignore quota/serialization errors */
    }
  }, [key, state])
  return [state, setState] as const
}

// Driving Hub tabs — shared by the desktop TabsList and the mobile bottom nav.
const DRIVING_TABS = [
  { value: 'stock', label: 'Park', icon: Car },
  { value: 'parcurs', label: 'Sesiuni', icon: Route },
  { value: 'calendar', label: 'Calendar', icon: CalendarDays },
  { value: 'contracts', label: 'Foi', icon: FileText },
  { value: 'reports', label: 'Rapoarte', icon: BarChart3 },
  { value: 'settings', label: 'Setări', icon: Settings },
] as const

// ── Main Page ──
export default function FoiParcurs() {
  const navigate = useNavigate()
  // Persist the tab + company/brand filters so a refresh keeps your context.
  const [activeTab, setActiveTab] = usePersistentState<'contracts' | 'parcurs' | 'stock' | 'calendar' | 'reports' | 'settings'>('fp.activeTab', 'stock')
  const [companyId, setCompanyId] = usePersistentState<number>('fp.companyId', 0)
  const [brand, setBrand] = usePersistentState<string>('fp.brand', '')
  const [choosingSession, setChoosingSession] = useState(false)
  // Shared portal target so a tab's toolbar (Calendar controls, Sesiuni filters)
  // renders on the same row as the tabs instead of a separate line below.
  const [tabToolbar, setTabToolbar] = useState<HTMLDivElement | null>(null)
  // Client vs internal drive filter — applies to the Sesiuni table + Calendar.
  const [driveType, setDriveType] = usePersistentState<'all' | 'client' | 'internal'>('fp.driveType', 'all')
  // Deep-link from the Rapoarte reconciliation report: ?correctSession=<id> opens
  // that session's Corectează on the Sesiuni tab. Reacts to the query (not just
  // mount) because the report is a tab within this same page — navigating here
  // doesn't remount the component.
  const [searchParams, setSearchParams] = useSearchParams()
  const [deepLinkCorrect, setDeepLinkCorrect] = useState<number | null>(null)
  useEffect(() => {
    const cs = searchParams.get('correctSession')
    if (!cs) return
    setActiveTab('parcurs')
    setDeepLinkCorrect(Number(cs))
    const next = new URLSearchParams(searchParams)
    next.delete('correctSession')
    setSearchParams(next, { replace: true })
  }, [searchParams]) // eslint-disable-line react-hooks/exhaustive-deps
  // Sales vs Service (Mașini de curtoazie) context — persisted, seeded from a
  // `?context=service` deep link. Forced back to 'sales' when the selected
  // company doesn't have Service enabled (see effect below).
  const [docType, setDocType] = usePersistentState<DocType>('fp.docType', contextFromSearch(window.location.search))

  const { data: companiesData } = useQuery({
    queryKey: ['fp-companies'],
    queryFn: () => foiParcursApi.getCompanies(),
    staleTime: 60_000,
  })

  // companyId === 0 means "All companies" (management view sees every company's
  // fleet/sessions at once). We no longer force-select the first company.
  const companies = companiesData?.companies ?? []

  // The header brand dropdown = the dealership's FRANCHISE brands (the company
  // as an institution + the marques it's franchised for), ALWAYS from the
  // company_brands catalog. The rental/courtesy stock can hold any car brand,
  // independent of the franchise — so in the Service context this franchise
  // filter is hidden (see below) and the rental list shows every brand.
  const { data: brandsData } = useQuery({
    queryKey: ['fp-brands', companyId],
    queryFn: () => foiParcursApi.getBrands(companyId),
    enabled: companyId > 0,
    staleTime: 60_000,
  })
  const brands = brandsData?.brands ?? []

  // Auto-select first brand when the company (and thus its brand list) changes
  useEffect(() => {
    const list = brandsData?.brands ?? []
    if (list.length === 0) {
      if (brand !== '') setBrand('')
    } else if (!list.includes(brand)) {
      setBrand(list[0])
    }
  }, [brandsData, brand])

  // Document types are per-company (user-defined); the standalone header type
  // dropdown shows when the company has more than one active type.
  const { data: documentTypesData } = useQuery({
    queryKey: ['fp-document-types', companyId],
    queryFn: () => foiParcursApi.getDocumentTypes(companyId),
    enabled: companyId > 0,
  })
  const documentTypes = documentTypesData?.types ?? []
  const selectedType = documentTypes.find((t) => t.key === docType)
  const isRentalContext = !!selectedType?.is_rental
  // Force back to Sales if the current type isn't among the company's active
  // types (e.g. company change) so tabs never query a missing pool.
  useEffect(() => {
    if (documentTypesData !== undefined && documentTypes.length && !documentTypes.some((t) => t.key === docType) && docType !== 'sales') {
      setDocType('sales')
    }
  }, [documentTypesData, documentTypes, docType, setDocType])

  const activeTabLabel = ({ stock: 'Driving Park', parcurs: 'Sesiuni Driving', calendar: 'Calendar', contracts: 'Foi de Parcurs', reports: 'Rapoarte', settings: 'Settings' } as const)[activeTab]
  // Third breadcrumb segment: the selected drive-type "section" (Client/Intern),
  // only on the two tabs the filter applies to. Names the label-less toggle.
  const driveTypeLabel = (activeTab === 'parcurs' || activeTab === 'calendar')
    ? (driveType === 'client' ? 'Clients' : driveType === 'internal' ? 'Intern' : null)
    : null

  // Company / brand / doc-type controls — rendered inline on desktop and inside
  // the mobile "Filtre" popover, so both stay bound to the same state.
  const headerFilters = (
    <>
      <Select value={String(companyId)} onValueChange={(v) => setCompanyId(Number(v))}>
        <SelectTrigger className="w-full md:w-56">
          <SelectValue placeholder="Selectează compania" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="0">Toate companiile</SelectItem>
          {companies.map((c) => (
            <SelectItem key={c.id} value={String(c.id)}>{c.company}</SelectItem>
          ))}
        </SelectContent>
      </Select>
      {docType === 'sales' && brands.length > 0 && (
        <Select value={brand} onValueChange={setBrand}>
          <SelectTrigger className="w-full md:w-44">
            <SelectValue placeholder="Selectează brandul" />
          </SelectTrigger>
          <SelectContent>
            {brands.map((b) => (
              <SelectItem key={b} value={b}>{b}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
      {documentTypes.length > 1 && <DocTypeSelect value={docType} types={documentTypes} onChange={setDocType} />}
    </>
  )

  return (
    <div className="space-y-6 pb-24 md:pb-0">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {/* Breadcrumb title — consistent "Driving Hub › <tab>" across all tabs. */}
        <div className="flex items-center gap-1.5 text-xl sm:text-2xl font-semibold tracking-tight">
          <span className="hidden text-muted-foreground md:inline">Driving Hub</span>
          <ChevronRight className="h-5 w-5 shrink-0 text-muted-foreground/50" />
          <span className={cn(driveTypeLabel && 'text-muted-foreground')}>{activeTabLabel}</span>
          {driveTypeLabel && (
            <>
              <ChevronRight className="h-5 w-5 shrink-0 text-muted-foreground/50" />
              <span>{driveTypeLabel}</span>
            </>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Button size="icon" title="Sesiune nouă" aria-label="Sesiune nouă" onClick={() => setChoosingSession(true)}>
            <Plus className="h-4 w-4" />
          </Button>
          {/* Desktop: company/brand/doc-type inline. Mobile: collapsed behind a
              "Filtre" popover so the header stays compact. */}
          <div className="hidden items-center gap-2 md:flex">{headerFilters}</div>
          <Popover>
            <PopoverTrigger asChild>
              <Button size="icon" variant="outline" className="md:hidden" title="Filtre companie" aria-label="Filtre companie">
                <Building2 className="h-4 w-4" />
              </Button>
            </PopoverTrigger>
            <PopoverContent align="end" className="w-64 space-y-2">{headerFilters}</PopoverContent>
          </Popover>
        </div>
      </div>

      <SessionTypeChooser
        open={choosingSession}
        onOpenChange={setChoosingSession}
        showRental={isRentalContext}
        onPick={(type) => {
          setChoosingSession(false)
          if (type === 'rental') {
            // Rent-a-car reuses the client test-drive form in the current
            // (rental) document-type context — deep-linked via ?context=<key>
            // so it runs the rental pricing + that type's contract.
            navigate(`/app/foi-parcurs/test-drive?context=${encodeURIComponent(docType)}`)
            return
          }
          navigate(type === 'client' ? '/app/foi-parcurs/test-drive' : '/app/foi-parcurs/internal')
        }}
      />

      <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as 'contracts' | 'parcurs' | 'stock' | 'calendar' | 'reports' | 'settings')}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <TabsList className="hidden md:inline-flex">
            <TabsTrigger value="stock" title="Driving Park" aria-label="Driving Park"><Car className="h-4 w-4" />Driving Park</TabsTrigger>
            <TabsTrigger value="parcurs" title="Sesiuni Driving" aria-label="Sesiuni Driving"><Route className="h-4 w-4" />Sesiuni Driving</TabsTrigger>
            <TabsTrigger value="calendar" title="Calendar" aria-label="Calendar"><CalendarDays className="h-4 w-4" />Calendar</TabsTrigger>
            <TabsTrigger value="contracts" title="Foi de Parcurs" aria-label="Foi de Parcurs"><FileText className="h-4 w-4" />Foi de Parcurs</TabsTrigger>
            <TabsTrigger value="reports" title="Rapoarte" aria-label="Rapoarte"><BarChart3 className="h-4 w-4" />Rapoarte</TabsTrigger>
            <TabsTrigger value="settings" title="Settings" aria-label="Settings"><Settings className="h-4 w-4" />Settings</TabsTrigger>
          </TabsList>
          {/* The active tab renders its toolbar (Calendar controls or Sesiuni
              filters) into this slot, so it shares the tabs' line. */}
          <div ref={setTabToolbar} className="flex flex-wrap items-center gap-2" />
        </div>
      </Tabs>

      {activeTab === 'contracts' && <ContractsTab companyId={companyId} brand={docType !== 'sales' ? '' : brand} toolbarSlot={tabToolbar} documentType={docType} />}
      {/* In the rental (Service) context the franchise brand filter doesn't apply —
          the courtesy stock is multi-brand — so pass an empty brand to show it all. */}
      {activeTab === 'parcurs' && <SessionsTab companyId={companyId} brand={docType !== 'sales' ? '' : brand} toolbarSlot={tabToolbar} driveType={driveType} onDriveTypeChange={setDriveType} documentType={docType} correctSession={deepLinkCorrect} onCorrectConsumed={() => setDeepLinkCorrect(null)} />}
      {activeTab === 'stock' && <StockTab companyId={companyId} brand={docType !== 'sales' ? '' : brand} toolbarSlot={tabToolbar} documentType={docType} />}
      {activeTab === 'calendar' && <CalendarTab companyId={companyId} brand={docType !== 'sales' ? '' : brand} toolbarSlot={tabToolbar} driveType={driveType} onDriveTypeChange={setDriveType} documentType={docType} />}
      {activeTab === 'reports' && <ReportsTab companyId={companyId} toolbarSlot={tabToolbar} documentType={docType} brand={docType !== 'sales' ? '' : brand} />}
      {activeTab === 'settings' && <SettingsTab documentType={docType} companyId={companyId} />}

      {/* Mobile bottom navigation — app-style tab bar (desktop uses the top TabsList). */}
      <nav className="fixed inset-x-0 bottom-0 z-40 border-t bg-background/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden">
        <div className="grid grid-cols-6">
          {DRIVING_TABS.map((t) => {
            const Icon = t.icon
            const active = activeTab === t.value
            return (
              <button
                key={t.value}
                type="button"
                onClick={() => setActiveTab(t.value)}
                aria-label={t.label}
                aria-current={active}
                className={cn(
                  'flex flex-col items-center gap-0.5 py-2 text-[10px] font-medium transition-colors',
                  active ? 'text-primary' : 'text-muted-foreground hover:text-foreground',
                )}
              >
                <Icon className="h-5 w-5" />
                <span className="max-w-full truncate px-0.5">{t.label}</span>
              </button>
            )
          })}
        </div>
      </nav>
    </div>
  )
}

// ── Contracts Tab — Form → Preview → Save Batch ──
export function ContractsTab({ companyId, brand = '', toolbarSlot, documentType = 'sales' }: { companyId: number; brand?: string; toolbarSlot?: HTMLElement | null; documentType?: DocType }) {
  return (
    <div className="space-y-4">
      <RouteSheetsTable companyId={companyId} brand={brand} toolbarSlot={toolbarSlot} documentType={documentType} />
    </div>
  )
}

// Inline odometer-boundary editor for the route-sheet KM cell. Reads as
// "start - end"; with edit permission it becomes two number inputs. Saving posts
// to /reading, which moves this boundary and — when the chain is contiguous —
// the shared reading on the adjacent session, enforcing the chain stays
// chronological and never dips below last month's close. Gated by the same
// permission as "Corectează" (test_drive.contracts.correct → canCorrect).
function KmCell({ c, canEdit }: { c: FoiContract; canEdit: boolean }) {
  const queryClient = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')

  // Only real drives (out now or finished) carry a genuine odometer span; planned/
  // pending/missed rows have placeholder km and are handled via the full form.
  const editable = canEdit && (c.status === 'FILLED' || c.status === 'COMPLETED')
  const label = `${c.km_start} - ${c.km_end}`

  const save = useMutation({
    mutationFn: () => foiParcursApi.adjustReading(c.id, { km_start: Number(start), km_end: Number(end) }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] })
      queryClient.invalidateQueries({ queryKey: ['fp-route-sheets'] })
      setEditing(false)
      toast.success('Kilometraj actualizat')
    },
    onError: (e: any) => toast.error(e?.data?.error || e?.message || 'Actualizarea a eșuat'),
  })

  if (!editing) {
    if (!editable) return <span className="text-xs whitespace-nowrap tabular-nums">{label}</span>
    return (
      <button
        type="button"
        onClick={() => { setStart(String(c.km_start)); setEnd(String(c.km_end)); setEditing(true) }}
        className="-mx-1 inline-flex items-center gap-1 rounded px-1 text-xs tabular-nums hover:bg-accent hover:text-accent-foreground"
        title="Editează kilometrajul"
      >
        {label}
        <Pencil className="h-3 w-3 opacity-40" />
      </button>
    )
  }

  const dirty = start !== String(c.km_start) || end !== String(c.km_end)
  const valid = start !== '' && end !== '' && Number.isFinite(Number(start)) &&
    Number.isFinite(Number(end)) && Number(end) >= Number(start)
  const submit = () => { if (dirty && valid) save.mutate() }

  return (
    <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
      <Input
        value={start} onChange={(e) => setStart(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter') submit(); if (e.key === 'Escape') setEditing(false) }}
        inputMode="numeric" aria-label="KM plecare" autoFocus
        className="h-7 w-20 px-1 text-xs tabular-nums"
      />
      <span className="text-muted-foreground">-</span>
      <Input
        value={end} onChange={(e) => setEnd(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter') submit(); if (e.key === 'Escape') setEditing(false) }}
        inputMode="numeric" aria-label="KM sosire"
        className="h-7 w-20 px-1 text-xs tabular-nums"
      />
      <Button size="sm" variant="ghost" className="h-7 w-7 p-0"
        disabled={!dirty || !valid || save.isPending} onClick={submit} title="Salvează">
        <Check className="h-3.5 w-3.5" />
      </Button>
      <Button size="sm" variant="ghost" className="h-7 w-7 p-0"
        disabled={save.isPending} onClick={() => setEditing(false)} title="Anulează">
        <X className="h-3.5 w-3.5" />
      </Button>
    </div>
  )
}

/** Inline-editable "Locul / Scopul" cell. Shows the resolved text (override →
 *  event/internal/client base); editing saves a per-session override. */
function ScopCell({ c, vehLabel, override, canEdit, vin, year, month, tdMax = 50 }: {
  c: FoiContract; vehLabel: string; override?: string; canEdit: boolean
  vin: string; year: number; month: number; tdMax?: number
}) {
  const queryClient = useQueryClient()
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState('')
  const display = resolveScop(c, vehLabel, override, tdMax)

  const save = useMutation({
    mutationFn: (t: string) => foiParcursApi.saveScop(vin, year, month, c.id, t),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['fp-route-sheets'] })
      setEditing(false)
      toast.success('Locul / Scopul actualizat')
    },
    onError: (e: any) => toast.error(e?.data?.error || e?.message || 'Actualizarea a eșuat'),
  })

  if (!editing) {
    if (!canEdit) return <span className="block max-w-[240px] truncate text-sm">{display}</span>
    return (
      <button
        type="button"
        onClick={(e) => { e.stopPropagation(); setText(override ?? display); setEditing(true) }}
        className="-mx-1 inline-flex max-w-[240px] items-center gap-1 rounded px-1 text-left text-sm hover:bg-accent hover:text-accent-foreground"
        title="Editează Locul / Scopul"
      >
        <span className="truncate">{display}</span>
        <Pencil className="h-3 w-3 shrink-0 opacity-40" />
      </button>
    )
  }

  const submit = () => save.mutate(text.trim())
  return (
    <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
      <Input
        value={text} onChange={(e) => setText(e.target.value)} autoFocus
        onKeyDown={(e) => { if (e.key === 'Enter') submit(); if (e.key === 'Escape') setEditing(false) }}
        className="h-7 w-[220px] px-1 text-sm" placeholder="Locul / Scopul"
      />
      <Button size="sm" variant="ghost" className="h-7 w-7 p-0" disabled={save.isPending} onClick={submit} title="Salvează">
        <Check className="h-3.5 w-3.5" />
      </Button>
      <Button size="sm" variant="ghost" className="h-7 w-7 p-0" onClick={() => setEditing(false)} title="Anulează">
        <X className="h-3.5 w-3.5" />
      </Button>
    </div>
  )
}

// ── Foi de Parcurs — one route sheet per car × month (cumulated driving
//    sessions for that vehicle that month), scoped to the header company.
//    Month is a filter; each row expands to its individual sessions and can
//    generate/store an AI-drafted legal Foaie de Parcurs (PDF) or Excel. ──
function RouteSheetsTable({ companyId, brand = '', toolbarSlot, documentType = 'sales' }: { companyId: number; brand?: string; toolbarSlot?: HTMLElement | null; documentType?: DocType }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const isMobile = useIsMobile()
  // Mobile taps open a simplified sessions pop-up instead of the inline expand.
  const [sessionsModalVin, setSessionsModalVin] = useState<string | null>(null)
  const [previewVin, setPreviewVin] = useState<string | null>(null)
  const [redistribute, setRedistribute] = useState<{ vin: string; gap: GapRow | null; sessions: WinSession[]; boundary?: 'start' | 'end' } | null>(null)
  const [correcting, setCorrecting] = useState<FoiContract | null>(null)
  const user = useAuthStore((s) => s.user)
  const isAdmin = ['admin', 'superadmin'].includes((user?.role_name ?? '').toLowerCase())
  // "Corectează" is gated by the role matrix (test_drive.contracts.correct); admins
  // bypass. Default-deny to match the backend decorator — absent grant → hidden.
  const canCorrect = isAdmin || !!user?.permissions?.['test_drive.contracts.correct']
  const correctMutation = useMutation({
    mutationFn: (vars: { id: number; data: CorrectionPayload }) =>
      foiParcursApi.correctSession(vars.id, vars.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] })
      queryClient.invalidateQueries({ queryKey: ['fp-route-sheets'] })
      setCorrecting(null)
    },
    onError: (e: any) => toast.error(e?.data?.error || e?.message || 'Corectarea a eșuat'),
  })
  // Finalizat / lock. Finalize = any route-sheet user; unlock (Deblochează) is
  // gated to Admin + Dep Contabilitate (test_drive.route_sheet.unlock).
  const canUnlock = isAdmin || !!user?.permissions?.['test_drive.route_sheet.unlock']
  const finalizeMutation = useMutation({
    mutationFn: (v: { vin: string; year: number; month: number }) =>
      foiParcursApi.finalizeRouteSheet(v.vin, v.year, v.month),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['fp-route-sheets'] }); toast.success('Foaie de parcurs finalizată (blocată).') },
    onError: (e: any) => toast.error(e?.data?.error || e?.message || 'Finalizarea a eșuat'),
  })
  const unlockMutation = useMutation({
    mutationFn: (v: { vin: string; year: number; month: number }) =>
      foiParcursApi.unlockRouteSheet(v.vin, v.year, v.month),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['fp-route-sheets'] }); toast.success('Foaie de parcurs deblocată.') },
    onError: (e: any) => toast.error(e?.data?.error || e?.message || 'Deblocarea a eșuat'),
  })
  const now = new Date()
  const [filterYear, setFilterYear] = usePersistentState<number>('fp.filterYear', now.getFullYear())
  const [filterMonth, setFilterMonth] = usePersistentState<number>('fp.filterMonth', now.getMonth() + 1) // 0 = all months
  const monthChosen = filterMonth !== 0 // a Foaie de parcurs is monthly — needs a specific month
  // Cosmetic export toggle: include/exclude internal (company) drives in the
  // generated foaie (PDF + Excel). Off drops them from the listing but keeps the
  // odometer span, so KM totals are unchanged and the stretch shows as a gap.
  const [includeInternal, setIncludeInternal] = usePersistentState('fp.routeSheet.includeInternal', true)

  const { data, isLoading } = useQuery({
    queryKey: ['foi-contracts-all', 'recent', companyId, documentType],
    queryFn: () =>
      foiParcursApi.getContracts({ company_id: companyId || undefined, per_page: 500, sort_by: 'created_at', sort_dir: 'DESC', document_type: documentType }),
    staleTime: 30_000,
  })

  // Vehicle catalog → Make/Model for each VIN (contracts only carry the VIN).
  const { data: vehData } = useQuery({
    queryKey: ['fp-vehicles', documentType],
    queryFn: () => foiParcursApi.getVehicles(false, documentType),
    staleTime: 60_000,
  })
  const vinMap = React.useMemo(
    () => new Map((vehData?.vehicles ?? []).map((v) => [v.vin, v])),
    [vehData],
  )

  // Per-company TD max (fp_km_configs.td_km_max) → the largest client drive still
  // labelled a plain "Test Drive"; longer ones read "Comodat / Test Drive" in the
  // Locul/Scopul column, matching the exported sheet. Falls back to 50 per company.
  const { data: kmCfgData } = useQuery({
    queryKey: ['fp-km-configs'],
    queryFn: () => foiParcursApi.getKmConfigs(),
    staleTime: 300_000,
  })
  const tdMaxByCompany = React.useMemo(
    () => new Map((kmCfgData?.configs ?? []).map((k) => [k.company_id, k.td_km_max])),
    [kmCfgData],
  )

  // Which cars already have a stored (generated) sheet for the selected period.
  const { data: storedData } = useQuery({
    queryKey: ['fp-route-sheets', companyId, filterYear, filterMonth],
    queryFn: () => foiParcursApi.listRouteSheets(companyId, filterYear, filterMonth),
    enabled: monthChosen,
    staleTime: 30_000,
  })
  const storedByVin = React.useMemo(() => {
    const m = new Map<string, StoredRouteSheet>()
    ;(storedData?.sheets ?? []).forEach((s) => m.set(s.vin, s))
    return m
  }, [storedData])

  const contracts = data?.contracts ?? []
  // Which month a session belongs to on its foaie — the date it was CLOSED
  // (returned) if closed, else its drive START (departure), else created_at.
  // Mirrors the backend route_sheet_service._period (shared in ./routeSheetScope)
  // so the on-screen listing and the stored/aggregated sheet agree: a drive out
  // across a month boundary lands in the month it was returned; an open drive stays
  // in its start month until it closes.
  const period = (c: (typeof contracts)[number]) => sessionPeriod(c)

  const years = React.useMemo(() => {
    const s = new Set<number>([now.getFullYear()])
    for (const c of contracts) s.add(period(c).year)
    return [...s].sort((a, b) => b - a)
  }, [contracts]) // eslint-disable-line react-hooks/exhaustive-deps

  // One row per car (VIN), cumulating the sessions that match the period filter.
  const cars = React.useMemo(() => {
    const map = new Map<string, { vin: string; sessions: typeof contracts }>()
    for (const c of contracts) {
      const p = period(c)
      if (p.year !== filterYear) continue
      if (filterMonth !== 0 && p.month !== filterMonth) continue
      // Ratate (no-show) sessions never drove — excluded from the sheet entirely.
      // Covers explicit MISSED + PLANNED past its grace window.
      if (c.td_status === 'missed') continue
      // Absorbed internal drives (soft-superseded by a gap redistribution) drop
      // out of the foaie in BOTH toggle states and out of the KM span — the
      // client/gap-fill km now covers their stretch (mirrors aggregate_month).
      if (c.absorbed_at) continue
      // Make filter (header dropdown): keep only cars whose catalog brand matches
      // the selected make. Brand is read from the full vehicle catalog
      // (getVehicles(false)), so archived/blocked cars of that make stay visible.
      if (brand && vinMap.get(c.vin)?.brand !== brand) continue
      let e = map.get(c.vin)
      if (!e) { e = { vin: c.vin, sessions: [] }; map.set(c.vin, e) }
      // Internal (company) drives are now LISTED alongside client drives (their
      // Locul/Scopul reads from the Comentariu), matching the generated foaie.
      e.sessions.push(c)
    }
    // A car needs at least one drive this month to get a foaie. kmMin/kmMax span
    // ALL of this car's in-month REAL drives (incl. internal, excl. PLANNED
    // bookings which have no odometer yet): an internal drive at the month edge
    // still contributes its KM as a boundary gap and keeps Total KM correct.
    return [...map.values()].filter((e) => e.sessions.length)
      .map((e) => ({ ...e, ...sheetKmSpan(e.sessions) }))
      .sort((a, b) => a.vin.localeCompare(b.vin))
  }, [contracts, filterYear, filterMonth, brand, vinMap])

  const toggle = (key: string) =>
    setExpanded((prev) => {
      const next = new Set(prev)
      next.has(key) ? next.delete(key) : next.add(key)
      return next
    })

  const monthName = (m: number) => new Date(2000, m - 1).toLocaleString('ro-RO', { month: 'long' })

  // Month/year date filters — inline on desktop, behind a "Perioadă" popover on mobile.
  const dateFilters = (
    <>
      <Select value={String(filterMonth)} onValueChange={(v) => setFilterMonth(Number(v))}>
        <SelectTrigger className="h-8 w-full md:w-[150px]"><SelectValue /></SelectTrigger>
        <SelectContent>
          <SelectItem value="0">Toate lunile</SelectItem>
          {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
            <SelectItem key={m} value={String(m)} className="capitalize">{monthName(m)}</SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select value={String(filterYear)} onValueChange={(v) => setFilterYear(Number(v))}>
        <SelectTrigger className="h-8 w-full md:w-[100px]"><SelectValue /></SelectTrigger>
        <SelectContent>
          {years.map((y) => <SelectItem key={y} value={String(y)}>{y}</SelectItem>)}
        </SelectContent>
      </Select>
    </>
  )
  const toolbar = (
    <div className="flex flex-wrap items-center gap-2">
      <div className="hidden items-center gap-2 md:flex">{dateFilters}</div>
      <Popover>
        <PopoverTrigger asChild>
          <Button type="button" variant="outline" size="sm" className="h-8 gap-1.5 md:hidden">
            <CalendarDays className="h-4 w-4" /> Perioadă
          </Button>
        </PopoverTrigger>
        <PopoverContent align="start" className="w-56 space-y-2">{dateFilters}</PopoverContent>
      </Popover>
      {!isLoading && <span className="text-xs text-muted-foreground">{cars.length} mașini</span>}
      <label className="ml-1 flex cursor-pointer items-center gap-1.5 text-xs text-muted-foreground"
        title="Include sesiunile interne (companie) în foaia de parcurs exportată (PDF/Excel)">
        <Switch checked={includeInternal} onCheckedChange={setIncludeInternal} />
        Sesiuni interne
      </label>
    </div>
  )
  // On the Foi de Parcurs tab this row rides the tabs line (via the portal slot);
  // standalone it renders in place.
  const toolbarNode = toolbarSlot ? createPortal(toolbar, toolbarSlot) : toolbar

  if (isLoading) return <div className="space-y-3">{toolbarNode}<TableSkeleton rows={6} columns={10} /></div>

  return (
    <div className="space-y-3">
      {toolbarNode}
      {!cars.length ? (
        <EmptyState
          icon={<FileText className="h-10 w-10" />}
          title="Nicio foaie de parcurs"
          description={contracts.length
            ? 'Nicio sesiune pentru perioada selectată. Schimbă luna/anul sau generează una nouă.'
            : 'Generează prima foaie de parcurs cu butonul de mai sus.'}
        />
      ) : (
        <Card className="overflow-hidden py-0">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-8" />
                <TableHead className="hidden lg:table-cell">Make</TableHead>
                <TableHead>Model</TableHead>
                <TableHead className="hidden xl:table-cell">VIN</TableHead>
                <TableHead className="hidden lg:table-cell">KM start</TableHead>
                <TableHead className="hidden lg:table-cell">KM end</TableHead>
                <TableHead className="hidden sm:table-cell">Total KM</TableHead>
                <TableHead className="hidden md:table-cell">Sesiuni</TableHead>
                <TableHead className="hidden md:table-cell">Clienți</TableHead>
                <TableHead className="text-right">Foaie de parcurs</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {cars.map((sheet) => {
                const isOpen = expanded.has(sheet.vin)
                const veh = vinMap.get(sheet.vin)
                // Odometer range + Total over the month's full span (incl. internal
                // drives that show as boundary gaps), so edge KM isn't dropped.
                const kmStart = Number.isFinite(sheet.kmMin) ? sheet.kmMin : Math.min(...sheet.sessions.map((c) => c.km_start ?? 0))
                const kmEnd = Number.isFinite(sheet.kmMax) ? sheet.kmMax : Math.max(...sheet.sessions.map((c) => c.km_end ?? 0))
                const totalKm = Math.max(0, kmEnd - kmStart)
                const stored = storedByVin.get(sheet.vin)
                // "Sesiuni interne" toggle filters this on-screen list (and the Excel
                // export): with it off, internal drives drop out and their km surface
                // as gap rows. A FINALIZED (locked) foaie is frozen, though — it always
                // shows its complete content regardless of the toggle, so flipping the
                // switch never changes a locked sheet. The KM span + header counts stay
                // full (odometer continuity) either way.
                const showInternal = showInternalForSheet(stored, includeInternal)
                const visibleSessions = showInternal ? sheet.sessions : sheet.sessions.filter((c) => !c.is_internal)
                const anomalies = sessionAnomalies(sheet.sessions)
                const clientCount = new Set(sheet.sessions.map((c) => c.client_name).filter(Boolean)).size

                return (
                  <React.Fragment key={sheet.vin}>
                    <TableRow
                      className={`cursor-pointer ${isOpen ? 'bg-primary/10 hover:bg-primary/15 border-l-2 border-l-primary' : 'hover:bg-muted/50'}`}
                      onClick={() => (isMobile ? setSessionsModalVin(sheet.vin) : toggle(sheet.vin))}
                    >
                      <TableCell className="py-2">
                        {isOpen ? <ChevronDown className="h-4 w-4 text-muted-foreground" /> : <ChevronRight className="h-4 w-4 text-muted-foreground" />}
                      </TableCell>
                      <TableCell className="hidden text-sm lg:table-cell">{veh?.mark || <span className="text-muted-foreground">—</span>}</TableCell>
                      <TableCell className="text-sm font-medium">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span>{veh?.model || <span className="text-muted-foreground">—</span>}</span>
                          {/* Archived / blocked cars still show here (they had trips this
                              month); badge them so they're distinguishable from active stock. */}
                          {veh && !veh.is_active && (
                            <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground">Arhivat</span>
                          )}
                          {veh?.is_active && (veh.locked_out || veh.blocked_now) && (
                            <span
                              className="rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold text-red-700 dark:bg-red-950/40 dark:text-red-300"
                              title={veh.lockout_note || undefined}
                            >
                              🔒 {(veh.locked_out ? veh.lockout_category : veh.active_block_category) || 'Blocat'}
                            </span>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="hidden font-mono text-xs text-muted-foreground xl:table-cell">{sheet.vin}</TableCell>
                      <TableCell className="hidden text-sm whitespace-nowrap lg:table-cell">{kmStart.toLocaleString('ro-RO')}</TableCell>
                      <TableCell className="hidden text-sm whitespace-nowrap lg:table-cell">{kmEnd.toLocaleString('ro-RO')}</TableCell>
                      <TableCell className="hidden text-sm whitespace-nowrap font-medium sm:table-cell">{totalKm.toLocaleString('ro-RO')} km</TableCell>
                      <TableCell className="hidden md:table-cell">{sheet.sessions.length}</TableCell>
                      <TableCell className="hidden md:table-cell">{clientCount}</TableCell>
                      <TableCell className="text-right" onClick={(e) => e.stopPropagation()}>
                        <div className="flex items-center justify-end gap-2">
                          {stored?.status === 'finalizat' ? (
                            <Badge className="bg-amber-600 text-white text-xs"
                              title={`Finalizat${stored.finalized_by_name ? ' de ' + stored.finalized_by_name : ''}${stored.finalized_at ? ' · ' + new Date(stored.finalized_at).toLocaleString('ro-RO') : ''} — blocată`}>
                              <Lock className="mr-1 h-3 w-3" /> Finalizat
                            </Badge>
                          ) : stored && (
                            <Badge className="bg-green-600 text-white text-xs"
                              title={`Salvat ${new Date(stored.generated_at).toLocaleString('ro-RO')}`}>
                              Salvat
                            </Badge>
                          )}
                          <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                              <Button variant="outline" size="sm" className="h-7 gap-1" disabled={!monthChosen}
                                title={monthChosen ? undefined : 'Selectează o lună'}>
                                <FileText className="h-3.5 w-3.5" />
                                {stored ? 'Vezi' : 'Generează'}
                                <ChevronDown className="h-3 w-3" />
                              </Button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end">
                              <DropdownMenuItem onClick={() => setPreviewVin(sheet.vin)}>
                                <FileText className="mr-2 h-4 w-4" /> PDF (previzualizare)
                              </DropdownMenuItem>
                              <DropdownMenuItem asChild>
                                <a href={foiParcursApi.getRouteSheetXlsxUrl(sheet.vin, filterYear, filterMonth, showInternal)} download>
                                  <FileSpreadsheet className="mr-2 h-4 w-4" /> Excel
                                </a>
                              </DropdownMenuItem>
                              {/* Per-session contract PDFs for the period as a ZIP —
                                  exactly the sessions in this row. In the menu so it's
                                  reachable on mobile too (no cramped action-cell icon). */}
                              <DropdownMenuItem asChild>
                                <a href={foiParcursApi.getRouteSheetContractsZipUrl(sheet.vin, filterYear, filterMonth, companyId, documentType)} download>
                                  <FileArchive className="mr-2 h-4 w-4" /> Contracte lună (ZIP)
                                </a>
                              </DropdownMenuItem>
                              {/* Finalizat / lock — freezes the foaie + its underlying sessions.
                                  Finalize: any user (needs a generated sheet). Unlock: conta/admin. */}
                              {stored && stored.status !== 'finalizat' && (
                                <>
                                  <DropdownMenuSeparator />
                                  <DropdownMenuItem
                                    disabled={finalizeMutation.isPending}
                                    onClick={() => finalizeMutation.mutate({ vin: sheet.vin, year: filterYear, month: filterMonth })}>
                                    <Lock className="mr-2 h-4 w-4" /> Finalizează (blochează)
                                  </DropdownMenuItem>
                                </>
                              )}
                              {stored?.status === 'finalizat' && (
                                <>
                                  <DropdownMenuSeparator />
                                  {canUnlock ? (
                                    <DropdownMenuItem
                                      disabled={unlockMutation.isPending}
                                      onClick={() => unlockMutation.mutate({ vin: sheet.vin, year: filterYear, month: filterMonth })}>
                                      <LockOpen className="mr-2 h-4 w-4" /> Deblochează
                                    </DropdownMenuItem>
                                  ) : (
                                    <DropdownMenuItem disabled>
                                      <Lock className="mr-2 h-4 w-4" /> Blocată — doar Contabilitate
                                    </DropdownMenuItem>
                                  )}
                                </>
                              )}
                              {/* Document driver(s) at an uncovered month start/end — opens
                                  the Rezolvă gap modal in boundary mode (no gap row needed). */}
                              <DropdownMenuSeparator />
                              <DropdownMenuItem
                                disabled={visibleSessions.length === 0}
                                onClick={() => setRedistribute({
                                  vin: sheet.vin, gap: null, boundary: 'end',
                                  sessions: [...visibleSessions]
                                    .sort((a, b) => (a.km_start ?? 0) - (b.km_start ?? 0) || (a.km_end ?? 0) - (b.km_end ?? 0))
                                    .map((s) => ({
                                      id: s.id, kmStart: s.km_start ?? 0, kmEnd: s.km_end ?? 0,
                                      driver: s.client_name || s.advisor_name || '—',
                                    })),
                                })}>
                                <UserPlus className="mr-2 h-4 w-4" /> Rezolvă / adaugă km
                              </DropdownMenuItem>
                            </DropdownMenuContent>
                          </DropdownMenu>
                        </div>
                      </TableCell>
                    </TableRow>
                    {isOpen && !isMobile && (
                      <TableRow className="bg-muted/20 hover:bg-muted/20">
                        <TableCell colSpan={10} className="p-0">
                          <div className="px-4 py-2">
                            <Table>
                              <TableHeader>
                                <TableRow>
                                  <TableHead>Data</TableHead>
                                  <TableHead>Client</TableHead>
                                  <TableHead>Locul / Scopul</TableHead>
                                  <TableHead className="hidden lg:table-cell">Distanță parcursă</TableHead>
                                  <TableHead className="hidden lg:table-cell">Distanță estimată</TableHead>
                                  <TableHead className="hidden md:table-cell">KM</TableHead>
                                  <TableHead>Status</TableHead>
                                  <TableHead className="text-right">PDF</TableHead>
                                </TableRow>
                              </TableHeader>
                              <TableBody>
                                {withGaps(visibleSessions, sheet.kmMin, sheet.kmMax).slice().reverse().map((row) => {
                                  if (row.gap) {
                                    return (
                                      <TableRow key={row.id} className="bg-amber-500/10">
                                        <TableCell className="text-xs text-muted-foreground whitespace-nowrap">
                                          {new Date(row.date).toLocaleDateString('ro-RO')}
                                        </TableCell>
                                        <TableCell><span className="text-muted-foreground text-xs">—</span></TableCell>
                                        <TableCell className="text-xs italic text-amber-700 dark:text-amber-500">Gap kilometraj (nejustificat)</TableCell>
                                        <TableCell className="hidden text-sm whitespace-nowrap font-medium lg:table-cell">{row.distance} km</TableCell>
                                        <TableCell className="hidden text-xs text-muted-foreground lg:table-cell">—</TableCell>
                                        <TableCell className="hidden text-xs whitespace-nowrap md:table-cell">{row.kmStart} - {row.kmEnd}</TableCell>
                                        <TableCell><Badge variant="outline" className="text-xs">Gap</Badge></TableCell>
                                        <TableCell className="text-right">
                                          <Button variant="outline" size="sm" className="h-7 px-2 text-xs"
                                            onClick={() => setRedistribute({
                                              vin: sheet.vin, gap: row,
                                              sessions: [...visibleSessions]
                                                .sort((a, b) => (a.km_start ?? 0) - (b.km_start ?? 0) || (a.km_end ?? 0) - (b.km_end ?? 0))
                                                .map((s) => ({
                                                  id: s.id, kmStart: s.km_start ?? 0, kmEnd: s.km_end ?? 0,
                                                  driver: s.client_name || s.advisor_name || '—',
                                                })),
                                            })}>
                                            Redistribuie
                                          </Button>
                                        </TableCell>
                                      </TableRow>
                                    )
                                  }
                                  const c = row.session
                                  const ss = sessionStatus(c)
                                  const hasPdf = c.status !== 'PENDING' && c.status !== 'PLANNED'
                                  return (
                                    <TableRow key={c.id} className={`${ss.rowClass} ${anomalies.has(c.id) ? 'bg-amber-500/10' : ''}`}>
                                      <TableCell className="text-xs whitespace-nowrap">
                                        <span className="text-muted-foreground">{new Date(driveDate(c)).toLocaleDateString('ro-RO')}</span>
                                        {anomalies.has(c.id) && (
                                          <span title={anomalies.get(c.id)} className="ml-1 inline-flex align-middle text-amber-600 dark:text-amber-500">
                                            <AlertTriangle className="h-3.5 w-3.5" />
                                          </span>
                                        )}
                                      </TableCell>
                                      <TableCell>
                                        <div className="flex items-center gap-1.5">
                                          <ClientCellContent c={c} />
                                          {c.is_internal && (
                                            <Badge variant="outline" className="shrink-0 text-[10px]">Intern</Badge>
                                          )}
                                        </div>
                                      </TableCell>
                                      <TableCell className="text-sm">
                                        <ScopCell
                                          c={c}
                                          vehLabel={[veh?.mark, veh?.model].filter(Boolean).join(' ')}
                                          tdMax={(veh?.company_id != null ? tdMaxByCompany.get(veh.company_id) : undefined) ?? 50}
                                          override={stored?.scop_overrides?.[String(c.id)]}
                                          canEdit={canCorrect}
                                          vin={sheet.vin} year={filterYear} month={filterMonth}
                                        />
                                      </TableCell>
                                      <TableCell className="hidden text-sm whitespace-nowrap lg:table-cell">
                                        {sessionActualKm(c) != null ? `${sessionActualKm(c)} km` : '—'}
                                      </TableCell>
                                      <TableCell className="hidden text-xs whitespace-nowrap text-muted-foreground lg:table-cell">{sessionEstimatedKm(c)} km</TableCell>
                                      <TableCell className="hidden whitespace-nowrap md:table-cell"><KmCell c={c} canEdit={canCorrect} /></TableCell>
                                      <TableCell>
                                        <div className="flex items-center gap-1">
                                          <Badge className={`text-xs ${ss.badgeClass}`}>{ss.label}</Badge>
                                          <ModifiedBadge session={c} />
                                        </div>
                                      </TableCell>
                                      <TableCell className="text-right">
                                        <div className="flex justify-end gap-1">
                                          {canCorrect && (
                                            <Button variant="outline" size="sm" className="h-7 px-2 text-xs"
                                              onClick={() => sessionStatus(c).key === 'planificat' ? navigate(`/app/foi-parcurs/test-drive?edit=${c.id}`) : setCorrecting(c)} title="Corectează">
                                              Corectează
                                            </Button>
                                          )}
                                          {hasPdf ? (
                                            <>
                                              <a href={foiParcursApi.getContractPdfUrl(c.id, 'legal')} target="_blank" rel="noopener" title="Legal PDF">
                                                <Button variant="outline" size="sm" className="h-7 px-2 text-xs">Legal</Button>
                                              </a>
                                              <a href={foiParcursApi.getContractPdfUrl(c.id, 'custom')} target="_blank" rel="noopener" title="Custom PDF">
                                                <Button variant="outline" size="sm" className="h-7 px-2 text-xs">Custom</Button>
                                              </a>
                                            </>
                                          ) : (
                                            !isAdmin && <span className="text-muted-foreground text-xs">—</span>
                                          )}
                                        </div>
                                      </TableCell>
                                    </TableRow>
                                  )
                                })}
                              </TableBody>
                            </Table>
                          </div>
                        </TableCell>
                      </TableRow>
                    )}
                  </React.Fragment>
                )
              })}
            </TableBody>
          </Table>
        </Card>
      )}

      {/* Mobile: tapping a car opens a simplified sessions pop-up (Data · Client ·
          KM · Acțiune). Desktop uses the inline expand above. */}
      <Dialog open={!!sessionsModalVin} onOpenChange={(o) => { if (!o) setSessionsModalVin(null) }}>
        <DialogContent className="max-h-[85vh] w-[95vw] max-w-lg overflow-y-auto">
          {(() => {
            const ms = sessionsModalVin ? cars.find((c) => c.vin === sessionsModalVin) : null
            if (!ms) return null
            const mv = vinMap.get(ms.vin)
            const msVisible = showInternalForSheet(storedByVin.get(ms.vin), includeInternal)
              ? ms.sessions : ms.sessions.filter((c) => !c.is_internal)
            const msAnom = sessionAnomalies(ms.sessions)
            const rows = withGaps(msVisible, ms.kmMin, ms.kmMax)
            return (
              <>
                <DialogHeader>
                  <DialogTitle className="text-base">{[mv?.mark, mv?.model].filter(Boolean).join(' ') || ms.vin}</DialogTitle>
                </DialogHeader>
                <Table className="w-full table-fixed">
                  <TableHeader>
                    <TableRow>
                      <TableHead className="w-10">Zi</TableHead>
                      <TableHead>Client</TableHead>
                      <TableHead className="w-24">KM</TableHead>
                      <TableHead className="w-16 text-right">Acțiune</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {rows.slice().reverse().map((row) => {
                      if (row.gap) {
                        return (
                          <TableRow key={row.id} className="bg-amber-500/10">
                            <TableCell className="text-xs whitespace-nowrap text-muted-foreground">{new Date(row.date).getDate()}</TableCell>
                            <TableCell className="text-xs italic text-amber-700 dark:text-amber-500">Gap km</TableCell>
                            <TableCell className="text-xs whitespace-nowrap">{row.kmStart} - {row.kmEnd}</TableCell>
                            <TableCell className="text-right">
                              <Button variant="outline" size="icon" className="h-8 w-8" title="Redistribuie km"
                                onClick={() => setRedistribute({
                                  vin: ms.vin, gap: row,
                                  sessions: [...msVisible]
                                    .sort((a, b) => (a.km_start ?? 0) - (b.km_start ?? 0) || (a.km_end ?? 0) - (b.km_end ?? 0))
                                    .map((s) => ({ id: s.id, kmStart: s.km_start ?? 0, kmEnd: s.km_end ?? 0, driver: s.client_name || s.advisor_name || '—' })),
                                })}>
                                <ArrowLeftRight className="h-3.5 w-3.5" />
                              </Button>
                            </TableCell>
                          </TableRow>
                        )
                      }
                      const c = row.session
                      return (
                        <TableRow key={c.id} className={msAnom.has(c.id) ? 'bg-amber-500/10' : ''}>
                          <TableCell className="text-xs whitespace-nowrap text-muted-foreground">{new Date(driveDate(c)).getDate()}</TableCell>
                          <TableCell className="overflow-hidden">
                            <div className="flex min-w-0 items-center gap-1.5">
                              <div className="min-w-0 break-words"><ClientCellContent c={c} hideCompany /></div>
                              {c.is_internal && <Badge variant="outline" className="shrink-0 text-[10px]">Intern</Badge>}
                            </div>
                          </TableCell>
                          <TableCell className="whitespace-nowrap text-xs"><KmCell c={c} canEdit={canCorrect} /></TableCell>
                          <TableCell className="text-right">
                            {canCorrect ? (
                              <Button variant="outline" size="icon" className="h-8 w-8" title="Corectează"
                                onClick={() => sessionStatus(c).key === 'planificat' ? navigate(`/app/foi-parcurs/test-drive?edit=${c.id}`) : setCorrecting(c)}>
                                <Pencil className="h-3.5 w-3.5" />
                              </Button>
                            ) : (
                              <span className="text-xs text-muted-foreground">—</span>
                            )}
                          </TableCell>
                        </TableRow>
                      )
                    })}
                    {rows.length === 0 && (
                      <TableRow><TableCell colSpan={4} className="text-center text-sm text-muted-foreground">Nicio sesiune.</TableCell></TableRow>
                    )}
                  </TableBody>
                </Table>
              </>
            )
          })()}
        </DialogContent>
      </Dialog>

      <RouteSheetPreviewDialog
        vin={previewVin}
        year={filterYear}
        month={filterMonth}
        includeInternal={includeInternal}
        stored={previewVin ? storedByVin.get(previewVin) ?? null : null}
        vehicleNorma={previewVin ? vinMap.get(previewVin)?.norma_combustibil ?? null : null}
        vehicleNormaEnergie={previewVin ? vinMap.get(previewVin)?.norma_energie ?? null : null}
        vehicleFuelType={previewVin ? vinMap.get(previewVin)?.fuel_type ?? null : null}
        canUnlock={canUnlock}
        onUnlock={(vin, year, month) => unlockMutation.mutate({ vin, year, month })}
        onClose={() => {
          setPreviewVin(null)
          queryClient.invalidateQueries({ queryKey: ['fp-route-sheets'] })
        }}
      />
      <GapRedistributeDialog
        data={redistribute}
        year={filterYear}
        month={filterMonth}
        onClose={(changed) => {
          setRedistribute(null)
          if (changed) {
            queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] })
            queryClient.invalidateQueries({ queryKey: ['fp-route-sheets'] })
          }
        }}
      />
      {correcting && (
        <CorrectSessionDialog
          session={correcting}
          submitting={correctMutation.isPending}
          onClose={() => setCorrecting(null)}
          onSubmit={(data) => correctMutation.mutate({ id: correcting.id, data })}
        />
      )}
    </div>
  )
}

// ── Rezolvă gap: EITHER absorb the km across the bounding sessions + up to 3
//    documented middle entries, OR document up to 3 "client extra" drivers. ──
// A session ordered along the odometer — the window the gap is distributed over.
type WinSession = { id: number; kmStart: number; kmEnd: number; driver: string }
// One session in the Absorb window: `km` is its NEW distance (draggable), `min`
// its original distance (can't shrink below — the gap only ever adds km).
type Seg = { id: number; driver: string; km: number; min: number }
type ExtraClient = {
  client_name: string; advisor_name: string
  km: string                     // distance — gap "Client extra" (auto-tiled)
  km_start: string; km_end: string  // explicit odometer — month-boundary mode
  date_from: string; date_to: string  // drive interval (date_to = return date)
  client_signature: string; license_photo: string | null
  license_number: string; license_expiry: string
}
// `day` seeds both interval ends (a same-day trip); `seed` overrides km fields.
const emptyExtraClient = (advisor: string, day: string, seed: Partial<ExtraClient> = {}): ExtraClient => ({
  client_name: '', advisor_name: advisor, km: '', km_start: '', km_end: '',
  date_from: day, date_to: day,
  client_signature: '', license_photo: null, license_number: '', license_expiry: '',
  ...seed,
})

// A single horizontal bar for the whole gap; drag the dividers between segments
// to move km from one neighbour to the next. Segment widths always sum to the
// gap, so it can never over-allocate.
const SEG_COLORS = ['bg-sky-500', 'bg-amber-500', 'bg-violet-500', 'bg-emerald-500', 'bg-rose-500']
function GapSplitBar({ segs, gapDist, onChange }: {
  segs: Seg[]; gapDist: number; onChange: (segs: Seg[]) => void
}) {
  const barRef = useRef<HTMLDivElement>(null)
  const dragIdx = useRef<number | null>(null)

  const bounds: number[] = []          // bounds[i] = cumulative km at end of seg i
  let acc = 0
  for (const s of segs) { acc += s.km; bounds.push(acc) }
  const startOf = (i: number) => (i === 0 ? 0 : bounds[i - 1])
  const pct = (km: number) => `${gapDist ? (km / gapDist) * 100 : 0}%`

  const moveDivider = (clientX: number) => {
    const idx = dragIdx.current
    if (idx == null || !barRef.current) return
    const rect = barRef.current.getBoundingClientRect()
    const kmAtMouse = Math.round(((clientX - rect.left) / rect.width) * gapDist)
    const pairStart = startOf(idx)
    const pairTotal = segs[idx].km + segs[idx + 1].km
    // Neither neighbour may drop below its original distance (`min`).
    const lo = segs[idx].min
    const hi = pairTotal - segs[idx + 1].min
    const leftKm = Math.max(lo, Math.min(hi, kmAtMouse - pairStart))
    onChange(segs.map((s, i) =>
      i === idx ? { ...s, km: leftKm } : i === idx + 1 ? { ...s, km: pairTotal - leftKm } : s))
  }

  return (
    <div
      ref={barRef}
      className="relative h-11 rounded-md overflow-hidden border flex select-none touch-none"
      onPointerMove={(e) => { if (dragIdx.current != null) moveDivider(e.clientX) }}
      onPointerUp={() => { dragIdx.current = null }}
      onPointerLeave={() => { dragIdx.current = null }}
    >
      {segs.map((s, i) => (
        <div key={i} className={`h-full ${SEG_COLORS[i % SEG_COLORS.length]} opacity-85 flex flex-col items-center justify-center text-white overflow-hidden`}
          style={{ width: pct(s.km) }}>
          {s.km > 0 && (
            <>
              <span className="truncate px-1 text-[10px] leading-none font-medium max-w-full">{s.driver || '—'}</span>
              <span className="text-[10px] leading-tight tabular-nums">{s.km}</span>
            </>
          )}
        </div>
      ))}
      {segs.slice(0, -1).map((_, i) => (
        <div key={`d${i}`}
          onPointerDown={(e) => { dragIdx.current = i; (e.currentTarget as Element).setPointerCapture?.(e.pointerId) }}
          className="absolute top-0 h-full w-4 -ml-2 cursor-ew-resize flex items-center justify-center z-10"
          style={{ left: pct(bounds[i]) }}>
          <div className="h-full w-0.5 bg-white/90" />
          <div className="absolute h-5 w-2.5 rounded-sm bg-white border border-slate-300 shadow" />
        </div>
      ))}
    </div>
  )
}

function ExtraClientCard({ idx, c, canRemove, onChange, onRemove, kmMode, dateMin, dateMax, multiDay }: {
  idx: number; c: ExtraClient; canRemove: boolean
  onChange: (patch: Partial<ExtraClient>) => void; onRemove: () => void
  // 'distance' → single KM field (gap tiling); 'odometer' → explicit km_start/km_end (boundary).
  kmMode: 'distance' | 'odometer'
  dateMin: string; dateMax: string; multiDay: boolean
}) {
  return (
    <div className="rounded-md border p-3 space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-muted-foreground">Client {idx + 1}</span>
        {canRemove && (
          <Button type="button" variant="ghost" size="icon" className="h-6 w-6" onClick={onRemove}>
            <XIcon className="h-3.5 w-3.5" />
          </Button>
        )}
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Nume client (șofer) *</Label>
        <PersonPicker value={c.client_name} onChange={(v) => onChange({ client_name: v })} placeholder="Caută client sau șofer" className="h-8" />
      </div>
      {/* Drive interval: a single "Data" for a same-day window, or De la → Până la
          (the return date) when the window spans more than one day. */}
      {multiDay ? (
        <div className="grid grid-cols-2 gap-2">
          <div className="space-y-1.5">
            <Label className="text-xs">De la *</Label>
            <Input type="date" min={dateMin} max={c.date_to || dateMax} className="h-8"
              value={c.date_from}
              onChange={(e) => onChange({ date_from: e.target.value, ...(c.date_to && c.date_to < e.target.value ? { date_to: e.target.value } : {}) })} />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">Până la *</Label>
            <Input type="date" min={c.date_from || dateMin} max={dateMax} className="h-8"
              value={c.date_to} onChange={(e) => onChange({ date_to: e.target.value })} />
          </div>
        </div>
      ) : (
        <div className="space-y-1.5">
          <Label className="text-xs">Data *</Label>
          <Input type="date" min={dateMin} max={dateMax} className="h-8 w-[160px]"
            value={c.date_from} onChange={(e) => onChange({ date_from: e.target.value, date_to: e.target.value })} />
        </div>
      )}
      {kmMode === 'odometer' ? (
        <div className="grid grid-cols-2 gap-2">
          <div className="space-y-1.5">
            <Label className="text-xs">KM plecare *</Label>
            <Input type="number" className="h-8" value={c.km_start} onChange={(e) => onChange({ km_start: e.target.value })} />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">KM sosire *</Label>
            <Input type="number" className="h-8" value={c.km_end} onChange={(e) => onChange({ km_end: e.target.value })} />
          </div>
        </div>
      ) : (
        <div className="space-y-1.5 w-[110px]">
          <Label className="text-xs">KM *</Label>
          <Input type="number" min={1} className="h-8" value={c.km} onChange={(e) => onChange({ km: e.target.value })} />
        </div>
      )}
      <div className="space-y-1.5">
        <Label className="text-xs">Consilier</Label>
        <Input className="h-8" placeholder="Nume consilier" value={c.advisor_name} onChange={(e) => onChange({ advisor_name: e.target.value })} />
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Permis de conducere (poză)</Label>
        <DriverLicenseSection
          photo={c.license_photo}
          onPhotoChange={(v) => onChange({ license_photo: v })}
          hasClient={!!c.client_name.trim()}
          onSelectClient={(cl) => onChange({ client_name: cl.display_name || cl.name || c.client_name })}
          onLicenseNumber={(v) => onChange({ license_number: v })}
          onLicenseExpiry={(v) => onChange({ license_expiry: v })}
        />
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Semnătură client *</Label>
        {c.client_signature ? (
          <div className="space-y-2">
            <div className="border rounded-lg p-2 bg-white"><img src={c.client_signature} alt="Semnătură client" className="max-h-[90px] mx-auto" /></div>
            <Button type="button" variant="outline" size="sm" onClick={() => onChange({ client_signature: '' })}>Resemnează</Button>
          </div>
        ) : (
          <SignatureCanvas onSave={(s) => onChange({ client_signature: s })} onClear={() => onChange({ client_signature: '' })} width={460} height={180} />
        )}
      </div>
    </div>
  )
}

function GapRedistributeDialog({ data, year, month, onClose }: {
  // `gap` present → resolve a detected odometer gap. `boundary` present (with
  // gap null) → document driver(s) at the uncovered month start/end (no gap row
  // triggered it), anchored to the first/last session, with explicit odometers.
  data: { vin: string; gap: GapRow | null; sessions: WinSession[]; boundary?: 'start' | 'end' } | null
  year: number
  month: number
  onClose: (changed: boolean) => void
}) {
  const user = useAuthStore((s) => s.user)
  const gap = data?.gap ?? null
  const isBoundary = !!data?.boundary
  const gapDist = gap?.distance ?? 0
  const sessions = data?.sessions ?? []
  const upperIdx = gap ? sessions.findIndex((s) => s.id === gap.before.id) : -1
  const lowerIdx = gap ? sessions.findIndex((s) => s.id === gap.after.id) : -1
  const [mode, setMode] = useState<'absorb' | 'extra' | 'event'>('absorb')
  const [bside, setBside] = useState<'start' | 'end'>('end')
  const [win, setWin] = useState<{ start: number; end: number }>({ start: 0, end: 0 })
  const [segs, setSegs] = useState<Seg[]>([])
  const [clients, setClients] = useState<ExtraClient[]>([])
  // "Eveniment" tab: attribute the whole gap to a promo event (no client docs).
  // The event spans an interval Început → Sfârșit (Plecare → Sosire on the sheet),
  // both clamped between the two bounding sessions.
  const [eventName, setEventName] = useState('')
  const [eventStart, setEventStart] = useState('')
  const [eventEnd, setEventEnd] = useState('')
  const [eventDriver, setEventDriver] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  const isoDay = (s: string) => (s ? new Date(s).toISOString().slice(0, 10) : '')
  const dFrom = gap ? isoDay(gap.dateFrom) : ''
  const dTo = gap ? isoDay(gap.dateTo) : ''

  // Month bounds — the selectable date range when documenting a boundary drive.
  const mm = String(month).padStart(2, '0')
  const monthStart = `${year}-${mm}-01`
  const monthEnd = `${year}-${mm}-${String(new Date(year, month, 0).getDate()).padStart(2, '0')}`
  // Odometer anchors for boundary mode (sessions arrive KM-sorted).
  const anchorEnd = sessions.length ? sessions[sessions.length - 1].kmEnd : null   // append after
  const anchorStart = sessions.length ? sessions[0].kmStart : null                 // prepend before
  // The date window offered per client: the gap span, or the whole month at a boundary.
  const dateMin = isBoundary ? monthStart : dFrom
  const dateMax = isBoundary ? monthEnd : dTo
  const multiDay = !!dateMin && !!dateMax && dateMin !== dateMax
  const kmMode: 'distance' | 'odometer' = isBoundary ? 'odometer' : 'distance'

  // The foaie period a gap belongs to — derived from the resolution date (which
  // is clamped between the two bounding sessions), falling back to the gap
  // window then the table filter. Keeps saving from breaking when the table is
  // on "Toate lunile" (month prop = 0, which the backend rejects).
  const periodFor = (iso: string) =>
    periodFromISODate(iso) ?? periodFromISODate(dTo || dFrom) ?? { year, month }

  // HR-calendar events overlapping this month — offered as quick-pick names in
  // the Eveniment tab (free text is also allowed).
  const periodMin = `${year}-${String(month).padStart(2, '0')}-01`
  const periodMax = `${year}-${String(month).padStart(2, '0')}-${String(new Date(year, month, 0).getDate()).padStart(2, '0')}`
  const { data: hrEvents } = useQuery({
    queryKey: ['hr-events-for-gap'],
    queryFn: () => hrApi.getEvents(),
    enabled: !!gap,
    staleTime: 60_000,
  })
  const periodEvents = (hrEvents ?? []).filter((e) => e.start_date <= periodMax && e.end_date >= periodMin)

  // Fresh distribution for a window [start,end]: each session at its original
  // distance, with the whole in-window gap placed on the immediate upper neighbour.
  const buildSegs = (start: number, end: number): Seg[] => {
    const winS = sessions.slice(start, end + 1)
    if (!winS.length) return []
    const span = winS[winS.length - 1].kmEnd - winS[0].kmStart
    const origSum = winS.reduce((t, s) => t + (s.kmEnd - s.kmStart), 0)
    const gapKm = span - origSum
    return winS.map((s) => {
      const orig = s.kmEnd - s.kmStart
      return { id: s.id, driver: s.driver, min: orig, km: orig + (s.id === gap?.before.id ? gapKm : 0) }
    })
  }

  // One boundary client, anchored to the adjacent session (append→km_start pinned,
  // prepend→km_end pinned); dated the month edge, widen-able into an interval.
  const seedBoundaryClients = (side: 'start' | 'end') => {
    const anchor = side === 'end' ? anchorEnd : anchorStart
    setClients([emptyExtraClient(user?.name ?? '', side === 'end' ? monthEnd : monthStart,
      side === 'end' ? { km_start: anchor != null ? String(anchor) : '' }
                     : { km_end: anchor != null ? String(anchor) : '' })])
  }

  const resetKey = data ? (data.boundary ? `b-${data.boundary}-${data.vin}` : `g-${data.gap?.id}`) : ''
  useEffect(() => {
    if (!data) return
    setError('')
    if (data.boundary) {
      setMode('extra')
      setBside(data.boundary)
      seedBoundaryClients(data.boundary)
      return
    }
    if (!gap || upperIdx < 0 || lowerIdx < 0) return
    setMode('absorb')
    setWin({ start: upperIdx, end: lowerIdx })
    setSegs(buildSegs(upperIdx, lowerIdx))
    // Default the first client to the FULL gap interval (dFrom → dTo) so a single
    // client covering the whole gap is pre-filled; the user narrows if needed.
    setClients([emptyExtraClient(user?.name ?? '', dFrom || dTo, { km: String(gap.distance), date_to: dTo || dFrom })])
    setEventName('')
    setEventStart(dFrom || dTo)
    setEventEnd(dTo || dFrom)
    setEventDriver(user?.name ?? '')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resetKey])

  const setWindow = (start: number, end: number) => { setWin({ start, end }); setSegs(buildSegs(start, end)) }
  // Add ANY session (need not be adjacent): the window grows to cover it and
  // everything in between, so the re-tile stays contiguous.
  const addSession = (idx: number) => setWindow(Math.min(win.start, idx), Math.max(win.end, idx))
  const removeUp = () => { if (win.start < upperIdx) setWindow(win.start + 1, win.end) }
  const removeDown = () => { if (win.end > lowerIdx) setWindow(win.start, win.end - 1) }
  // Back to the starting point: just the two neighbours, whole gap on the upper one.
  const resetAbsorb = () => setWindow(upperIdx, lowerIdx)

  const switchBoundary = (side: 'start' | 'end') => { setBside(side); seedBoundaryClients(side); setError('') }

  const setClient = (i: number, patch: Partial<ExtraClient>) =>
    setClients((p) => p.map((c, idx) => (idx === i ? { ...c, ...patch } : c)))
  const addClient = () => setClients((p) => {
    if (p.length >= 3) return p
    if (isBoundary && bside === 'end') // chain the next slice onto the previous end
      return [...p, emptyExtraClient(user?.name ?? '', monthEnd, { km_start: p[p.length - 1]?.km_end || '' })]
    if (isBoundary && bside === 'start')
      return [...p, emptyExtraClient(user?.name ?? '', monthStart, { km_end: p[p.length - 1]?.km_start || '' })]
    return [...p, emptyExtraClient(user?.name ?? '', dTo || dFrom)]
  })
  const removeClient = (i: number) => setClients((p) => p.filter((_, idx) => idx !== i))

  const num = (s: string) => Number(s || 0)
  const extraSum = clients.reduce((s, c) => s + num(c.km), 0)
  const winSpan = segs.reduce((t, s) => t + s.km, 0) // = window km span; bar fills 100%
  const minSum = segs.reduce((t, s) => t + s.min, 0)
  const windowGapTotal = winSpan - minSum // all unaccounted km inside the window (may span >1 gap)
  const extraGaps = windowGapTotal - gapDist // >0 when the window also covers other gaps
  const outOfWindow = sessions.map((_, i) => i).filter((i) => i < win.start || i > win.end)

  // Re-tiled km range each session covers (row labels), anchored at the window start.
  const ranges: { from: number; to: number }[] = []
  if (segs.length && sessions[win.start]) {
    let cur = sessions[win.start].kmStart
    for (const s of segs) { ranges.push({ from: cur, to: cur + s.km }); cur += s.km }
  }

  // Boundary chain: contiguous KM across the 1–3 documented clients, connecting
  // to the anchor session (append starts at its end / prepend ends at its start).
  const boundaryChainError = (): string | null => {
    const arr = clients.map((c) => ({ ks: num(c.km_start), ke: num(c.km_end) }))
    if (!arr.length) return 'Adaugă cel puțin un client.'
    if (bside === 'end') {
      if (anchorEnd == null) return 'Nu există o sesiune de ancorat în această lună.'
      if (arr[0].ks !== anchorEnd) return `Primul client trebuie să înceapă la ${anchorEnd} km (sfârșitul ultimei sesiuni).`
    } else {
      if (anchorStart == null) return 'Nu există o sesiune de ancorat în această lună.'
      if (arr[arr.length - 1].ke !== anchorStart) return `Ultimul client trebuie să se termine la ${anchorStart} km (începutul primei sesiuni).`
    }
    for (let i = 1; i < arr.length; i++) if (arr[i].ks !== arr[i - 1].ke) return 'Kilometrajul trebuie să fie continuu între clienți.'
    return null
  }

  const clientsDocumented = clients.every((c) => c.client_name.trim() && c.client_signature && c.date_from)
  const canSaveAbsorb = !!gap && segs.length >= 2
  const canSaveExtra = !!gap && extraSum === gapDist && clientsDocumented && clients.every((c) => num(c.km) > 0)
  const canSaveEvent = !!gap && !!eventName.trim() && !!eventStart && !!eventEnd && eventStart <= eventEnd
  const canSaveBoundary = isBoundary && clientsDocumented &&
    clients.every((c) => num(c.km_end) > num(c.km_start)) && boundaryChainError() === null
  const canSave = isBoundary ? canSaveBoundary
    : mode === 'absorb' ? canSaveAbsorb : mode === 'extra' ? canSaveExtra : canSaveEvent

  // Interval → { date: departure, end_date?: return } (end_date only when it
  // spans days; reuses the event feature's return_datetime plumbing).
  const dateFields = (c: ExtraClient) => ({
    date: c.date_from,
    end_date: c.date_to && c.date_to !== c.date_from ? c.date_to : undefined,
  })
  const docFields = (c: ExtraClient) => ({
    advisor_name: c.advisor_name.trim() || undefined,
    client_signature: c.client_signature,
    driver_license_photo: c.license_photo || undefined,
    driver_license_number: c.license_number.trim() || undefined,
    driver_license_expiry: c.license_expiry.trim() || undefined,
  })

  const saveAbsorb = async () => {
    if (!gap || !data || segs.length < 2) return
    setSaving(true); setError('')
    try {
      const p = periodFor(dTo || dFrom)
      await foiParcursApi.retileGap({
        vin: data.vin, year: p.year, month: p.month,
        allocations: segs.map((s) => ({ id: s.id, distance: s.km })),
      })
      onClose(true)
    } catch (e: any) {
      setError(e?.data?.error || e?.message || 'Redistribuirea a eșuat')
    } finally {
      setSaving(false)
    }
  }

  const saveExtra = async () => {
    if (!gap || !data) return
    for (const c of clients) {
      if (!c.client_name.trim()) return setError('Fiecare client trebuie să aibă un nume.')
      if (num(c.km) <= 0) return setError('Fiecare client trebuie să aibă KM > 0.')
      if (!c.date_from) return setError('Fiecare client trebuie să aibă o dată.')
      if (!c.client_signature) return setError('Fiecare client trebuie să semneze.')
    }
    if (extraSum !== gapDist) return setError(`Suma KM (${extraSum}) trebuie să fie ${gapDist} km.`)
    let cursor = gap.kmStart
    const contracts = clients.map((c) => {
      const km = num(c.km)
      const item = { ...dateFields(c), client_name: c.client_name.trim(), km_start: cursor, km_end: cursor + km, ...docFields(c) }
      cursor += km
      return item
    })
    setSaving(true); setError('')
    try {
      const p = periodFor(clients[0]?.date_from || dTo || dFrom)
      await foiParcursApi.redistributeGap(data.vin, p.year, p.month, contracts)
      onClose(true)
    } catch (e: any) {
      setError(e?.data?.error || e?.message || 'Redistribuirea a eșuat')
    } finally {
      setSaving(false)
    }
  }

  // Boundary: document driver(s) at the uncovered month start/end via explicit
  // odometer (contiguity-checked, anchored to the first/last session). Reuses the
  // redistribute_gap endpoint — each client becomes a documented gap-fill session.
  const saveBoundary = async () => {
    if (!data) return
    for (const c of clients) {
      if (!c.client_name.trim()) return setError('Fiecare client trebuie să aibă un nume.')
      if (!c.date_from) return setError('Fiecare client trebuie să aibă o dată.')
      if (!(num(c.km_end) > num(c.km_start))) return setError('KM sosire trebuie să fie mai mare decât KM plecare.')
      if (!c.client_signature) return setError('Fiecare client trebuie să semneze.')
    }
    const chainErr = boundaryChainError()
    if (chainErr) return setError(chainErr)
    const contracts = clients.map((c) => ({
      ...dateFields(c), client_name: c.client_name.trim(),
      km_start: num(c.km_start), km_end: num(c.km_end), ...docFields(c),
    }))
    setSaving(true); setError('')
    try {
      const p = periodFor(clients[0]?.date_from || monthEnd)
      await foiParcursApi.redistributeGap(data.vin, p.year, p.month, contracts)
      onClose(true)
    } catch (e: any) {
      setError(e?.data?.error || e?.message || 'Adăugarea a eșuat')
    } finally {
      setSaving(false)
    }
  }

  // Attribute the whole gap to a promo event: one gap-fill session tagged
  // source='gap-event', rendered as "participare la {event}" on the sheet. No
  // client / signature / license — just the event name, date and consilier.
  const saveEvent = async () => {
    if (!gap || !data) return
    if (!eventName.trim()) return setError('Numele evenimentului este obligatoriu.')
    if (eventStart && eventEnd && eventStart > eventEnd) return setError('Sfârșitul trebuie să fie după început.')
    setSaving(true); setError('')
    try {
      const p = periodFor(eventStart)
      await foiParcursApi.redistributeGap(data.vin, p.year, p.month, [
        buildEventGapContract(gap, { eventName, eventDate: eventStart, eventEnd, eventDriver }),
      ])
      onClose(true)
    } catch (e: any) {
      setError(e?.data?.error || e?.message || 'Redistribuirea a eșuat')
    } finally {
      setSaving(false)
    }
  }

  const Tally = ({ sum }: { sum: number }) => (
    <div className={`text-xs font-medium ${sum === gapDist ? 'text-emerald-600' : 'text-red-600'}`}>
      Alocat {sum} / {gapDist} km {sum === gapDist ? '✓' : `(${gapDist - sum > 0 ? '−' : '+'}${Math.abs(gapDist - sum)})`}
    </div>
  )

  // Shared "up to 3 documented drivers" editor — used by gap Client extra and by
  // the month-boundary flow (kmMode switches the KM inputs; dates are per client).
  // A render FUNCTION, not a nested component: rendering `<Component/>` defined
  // inline would remount the inputs (and drop focus) on every keystroke.
  const renderClientExtraList = (hint: React.ReactNode) => (
    <>
      {clients.map((c, i) => (
        <ExtraClientCard
          key={i} idx={i} c={c} canRemove={clients.length > 1}
          onChange={(patch) => setClient(i, patch)} onRemove={() => removeClient(i)}
          kmMode={kmMode} dateMin={dateMin} dateMax={dateMax} multiDay={multiDay}
        />
      ))}
      {clients.length < 3 && (
        <Button type="button" variant="outline" size="sm" className="h-7" onClick={addClient}>
          <Plus className="mr-1 h-3.5 w-3.5" /> Adaugă client
        </Button>
      )}
      <p className="text-[11px] text-muted-foreground">{hint}</p>
    </>
  )

  return (
    <Dialog open={!!data} onOpenChange={(o) => { if (!o) onClose(false) }}>
      <DialogContent className="w-[95vw] max-w-[1080px] sm:max-w-[1080px] max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{isBoundary ? 'Adaugă km lipsă (început/sfârșit de lună)' : 'Rezolvă gap'}</DialogTitle>
        </DialogHeader>

        {/* ── Boundary: document driver(s) at the uncovered month start/end ── */}
        {isBoundary && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-2">
              <Button type="button" variant={bside === 'start' ? 'default' : 'outline'} size="sm" className="h-8"
                onClick={() => switchBoundary('start')}>Început de lună</Button>
              <Button type="button" variant={bside === 'end' ? 'default' : 'outline'} size="sm" className="h-8"
                onClick={() => switchBoundary('end')}>Sfârșit de lună</Button>
            </div>
            <p className="text-sm text-muted-foreground">
              {sessions.length === 0
                ? 'Nu există sesiuni în această lună de ancorat.'
                : bside === 'end'
                  ? <>Continuă odometrul de la <b>{anchorEnd} km</b> (sfârșitul ultimei sesiuni) în sus.</>
                  : <>Se oprește la <b>{anchorStart} km</b> (începutul primei sesiuni); introdu KM de plecare mai jos.</>}
            </p>
            {renderClientExtraList(<>Clienții acoperă km-ii în ordine, {bside === 'end' ? 'pornind de la' : 'terminând la'} ancora sesiunii; kilometrajul trebuie să fie continuu.</>)}
          </div>
        )}

        {gap && !isBoundary && (
          <>
            <p className="text-sm text-muted-foreground">
              {gap.distance} km nejustificați ({gap.kmStart} → {gap.kmEnd}) · între {dFrom} și {dTo}
            </p>
            <Tabs value={mode} onValueChange={(v) => { setMode(v as 'absorb' | 'extra' | 'event'); setError('') }}>
              <TabsList className="grid w-full grid-cols-3">
                <TabsTrigger value="absorb">Absorb în sesiuni</TabsTrigger>
                <TabsTrigger value="extra">Client extra</TabsTrigger>
                <TabsTrigger value="event">Eveniment</TabsTrigger>
              </TabsList>

              {/* ── Absorb: distribute the gap across a window of EXISTING sessions (no new lines) ── */}
              <TabsContent value="absorb" className="space-y-3 pt-2">
                <p className="text-xs text-muted-foreground">
                  Distribuie km-ii între sesiunile existente — trage de separatoare. Adaugă orice altă sesiune din lună (nu doar vecinii) cu selectorul de mai jos. Nu se creează linii noi.
                </p>

                <div className="flex items-center justify-between gap-2">
                  <div className="text-xs">
                    <span className="font-medium">Total de distribuit: {windowGapTotal} km</span>
                    {extraGaps > 0 && (
                      <span className="ml-1 text-amber-600">· fereastra acoperă și alte gap-uri (+{extraGaps} km)</span>
                    )}
                  </div>
                  <Button type="button" variant="ghost" size="sm" className="h-7 text-xs" onClick={resetAbsorb}>
                    <RotateCcw className="mr-1 h-3.5 w-3.5" /> Resetează
                  </Button>
                </div>

                <GapSplitBar segs={segs} gapDist={winSpan} onChange={setSegs} />

                <div className="rounded-md border divide-y text-sm">
                  {segs.map((s, i) => {
                    const r = ranges[i]
                    const extra = s.km - s.min
                    const absIdx = win.start + i
                    const isOutermostAdded =
                      (absIdx === win.start && win.start < upperIdx) ||
                      (absIdx === win.end && win.end > lowerIdx)
                    return (
                      <div key={s.id} className="flex items-center gap-2 p-2">
                        <span className={`h-3 w-3 rounded-sm ${SEG_COLORS[i % SEG_COLORS.length]} opacity-85 shrink-0`} />
                        <span className="flex-1 font-medium truncate">{s.driver}</span>
                        <span className="text-[11px] text-muted-foreground tabular-nums whitespace-nowrap">{r?.from} → {r?.to}</span>
                        <Badge variant="outline" className="tabular-nums">{s.km} km</Badge>
                        {extra > 0 && <Badge className="bg-emerald-600 hover:bg-emerald-600 tabular-nums">+{extra}</Badge>}
                        {isOutermostAdded && (
                          <Button type="button" variant="ghost" size="icon" className="h-7 w-7"
                            onClick={absIdx === win.start ? removeUp : removeDown}>
                            <XIcon className="h-3.5 w-3.5" />
                          </Button>
                        )}
                      </div>
                    )
                  })}
                </div>

                {outOfWindow.length > 0 && (
                  <Select value="" onValueChange={(v) => addSession(Number(v))}>
                    <SelectTrigger className="h-8 text-sm w-full">
                      <SelectValue placeholder="+ Adaugă o sesiune din lună (oricare)" />
                    </SelectTrigger>
                    <SelectContent>
                      {outOfWindow.some((i) => i < win.start) && (
                        <SelectGroup>
                          <SelectLabel>Mai sus (înainte de gap)</SelectLabel>
                          {outOfWindow.filter((i) => i < win.start).map((idx) => (
                            <SelectItem key={sessions[idx].id} value={String(idx)}>
                              {sessions[idx].driver} · {sessions[idx].kmStart}–{sessions[idx].kmEnd} km
                            </SelectItem>
                          ))}
                        </SelectGroup>
                      )}
                      {outOfWindow.some((i) => i > win.end) && (
                        <SelectGroup>
                          <SelectLabel>Mai jos (după gap)</SelectLabel>
                          {outOfWindow.filter((i) => i > win.end).map((idx) => (
                            <SelectItem key={sessions[idx].id} value={String(idx)}>
                              {sessions[idx].driver} · {sessions[idx].kmStart}–{sessions[idx].kmEnd} km
                            </SelectItem>
                          ))}
                        </SelectGroup>
                      )}
                    </SelectContent>
                  </Select>
                )}
                <p className="text-[11px] text-muted-foreground">
                  Adăugarea unei sesiuni mai îndepărtate include automat și sesiunile dintre ele (rămâne continuu). Pentru un șofer nou documentat, folosește fila <b>Client extra</b>.
                </p>
              </TabsContent>

              {/* ── Client extra: up to 3 documented drivers tiling the gap ── */}
              <TabsContent value="extra" className="space-y-3 pt-2">
                <div className="flex items-center justify-end gap-3">
                  <Tally sum={extraSum} />
                </div>
                {renderClientExtraList(<>Clienții acoperă gap-ul în ordine ({gap.kmStart} → {gap.kmEnd}); suma KM trebuie să fie {gap.distance}.</>)}
              </TabsContent>

              {/* ── Eveniment: attribute the whole gap to one promo event ── */}
              <TabsContent value="event" className="space-y-3 pt-2">
                <div className="rounded-md border bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
                  Toți cei <span className="font-medium text-foreground">{gap.distance} km</span> ({gap.kmStart} → {gap.kmEnd}) se atribuie evenimentului. Pe foaia de parcurs apar ca „Deplasare în interes de serviciu — participare la {eventName.trim() || '<eveniment>'}, în scop de promovare”.
                </div>
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <Label className="text-xs">Eveniment *</Label>
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <Button type="button" variant="outline" size="sm" className="h-7" disabled={!periodEvents.length}
                          title={periodEvents.length ? undefined : 'Niciun eveniment în această lună'}>
                          <Search className="mr-1 h-3.5 w-3.5" /> Din evenimente
                        </Button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end" className="max-h-[240px] overflow-y-auto">
                        {periodEvents.map((e) => (
                          <DropdownMenuItem key={e.id} onClick={() => setEventName(e.name)}>
                            <span className="truncate">{e.name}</span>
                            <span className="ml-2 text-xs text-muted-foreground">{e.start_date}{e.end_date && e.end_date !== e.start_date ? `–${e.end_date}` : ''}</span>
                          </DropdownMenuItem>
                        ))}
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </div>
                  <Input className="h-8" placeholder="Nume eveniment" value={eventName} onChange={(e) => setEventName(e.target.value)} />
                </div>
                <div className="grid grid-cols-3 gap-3">
                  <div className="space-y-1.5">
                    <Label className="text-xs">Început (plecare)</Label>
                    <Input type="date" min={dFrom} max={dTo} className="h-8" value={eventStart}
                      onChange={(e) => setEventStart(e.target.value)} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-xs">Sfârșit (sosire)</Label>
                    <Input type="date" min={eventStart || dFrom} max={dTo} className="h-8" value={eventEnd}
                      onChange={(e) => setEventEnd(e.target.value)} />
                  </div>
                  <div className="space-y-1.5">
                    <Label className="text-xs">Șofer / consilier</Label>
                    <PersonPicker value={eventDriver} onChange={setEventDriver} placeholder="Client sau utilizator" className="h-8" />
                  </div>
                </div>
              </TabsContent>
            </Tabs>
          </>
        )}
        {error && <div className="text-sm text-red-600">{error}</div>}
        <DialogFooter>
          <Button variant="outline" onClick={() => onClose(false)} disabled={saving}>Anulează</Button>
          <Button onClick={isBoundary ? saveBoundary : mode === 'absorb' ? saveAbsorb : mode === 'extra' ? saveExtra : saveEvent} disabled={saving || !canSave}>
            {saving ? <Loader2 className="mr-1.5 h-4 w-4 animate-spin" /> : <Save className="mr-1.5 h-4 w-4" />}
            Salvează
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ── Foaie de Parcurs — collect Normă/Alimentări, generate (AI), preview, download ──
type AlimRow = { date: string; bon: string; liters: string; lei: string; unit: 'l' | 'kWh'; receipt?: RouteSheetFile | null }
type EventRow = { name: string; start: string; end: string }

/** Button that opens a file picker (image/PDF) and calls back with the file. */
function FileButton({ onPick, label, disabled }: { onPick: (f: File) => void; label: string; disabled?: boolean }) {
  const ref = useRef<HTMLInputElement>(null)
  return (
    <>
      <input ref={ref} type="file" accept="image/png,image/jpeg,image/webp,application/pdf" className="hidden"
        onChange={(e) => { const f = e.target.files?.[0]; if (f) onPick(f); if (ref.current) ref.current.value = '' }} />
      <Button type="button" variant="outline" size="sm" disabled={disabled} onClick={() => ref.current?.click()}>
        <Paperclip className="mr-1 h-3.5 w-3.5" /> {label}
      </Button>
    </>
  )
}

function RouteSheetPreviewDialog({ vin, year, month, includeInternal = true, stored, vehicleNorma, vehicleNormaEnergie, vehicleFuelType, canUnlock = false, onUnlock, onClose }: {
  vin: string | null; year: number; month: number; includeInternal?: boolean; stored: StoredRouteSheet | null
  vehicleNorma: number | null; vehicleNormaEnergie: number | null; vehicleFuelType: string | null
  canUnlock?: boolean; onUnlock?: (vin: string, year: number, month: number) => void; onClose: () => void
}) {
  const finalized = stored?.status === 'finalizat'
  const usesTank = usesFuelTank(vehicleFuelType || undefined)
  const usesBatt = usesBattery(vehicleFuelType || undefined)
  const [url, setUrl] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [pdfOpen, setPdfOpen] = useState(false) // mobile: PDF opens in a pop-up (no inline preview)
  const [error, setError] = useState('')
  const [norma, setNorma] = useState('')
  const [normaEnergie, setNormaEnergie] = useState('')
  const [alim, setAlim] = useState<AlimRow[]>([])
  const [events, setEvents] = useState<EventRow[]>([])
  const [attachments, setAttachments] = useState<RouteSheetFile[]>([])
  const [busyReceipt, setBusyReceipt] = useState<number | null>(null)
  const [busyAttach, setBusyAttach] = useState(false)

  // Period bounds for "Din evenimente" (HR calendar events that fall in the month).
  const periodMin = `${year}-${String(month).padStart(2, '0')}-01`
  const periodMax = `${year}-${String(month).padStart(2, '0')}-${String(new Date(year, month, 0).getDate()).padStart(2, '0')}`
  const { data: hrEvents } = useQuery({
    queryKey: ['hr-events-for-routesheet'],
    queryFn: () => hrApi.getEvents(),
    enabled: !!vin,
    staleTime: 60_000,
  })
  const periodEvents = (hrEvents ?? []).filter((e) => e.start_date <= periodMax && e.end_date >= periodMin)

  const load = useCallback(async (regenerate: boolean) => {
    if (!vin) return
    setLoading(true); setError('')
    try {
      const alimentari: RouteSheetAlimentare[] = alim
        .filter((a) => a.date || a.bon || a.liters || a.lei || a.receipt)
        .map((a) => ({ date: a.date, bon: a.bon, liters: Number(a.liters || 0), lei: Number(a.lei || 0), unit: a.unit, receipt: a.receipt ?? null }))
      const evPayload: RouteSheetEvent[] = events
        .filter((e) => e.name.trim())
        .map((e) => ({ name: e.name.trim(), start: e.start, end: e.end || e.start }))
      const blob = await foiParcursApi.generateRouteSheetPdf(vin, year, month, {
        regenerate, norma: norma ? Number(norma) : null, norma_energie: normaEnergie ? Number(normaEnergie) : null, alimentari, events: evPayload, includeInternal,
      })
      setUrl((prev) => { if (prev) URL.revokeObjectURL(prev); return URL.createObjectURL(blob) })
    } catch (e: any) {
      setError(e?.message || 'Eroare la generarea documentului')
    } finally {
      setLoading(false)
    }
  }, [vin, year, month, norma, normaEnergie, alim, events, includeInternal])

  // On open: prefill the form from the stored sheet, and if one exists show it.
  useEffect(() => {
    setPdfOpen(false) // close the mobile PDF viewer whenever the dialog switches/closes
    if (!vin) return
    // Prefill Normă from the stored sheet, else fall back to the car profile.
    setNorma(
      stored?.norma_combustibil != null ? String(stored.norma_combustibil)
        : vehicleNorma != null ? String(vehicleNorma) : '',
    )
    setNormaEnergie(
      stored?.norma_energie != null ? String(stored.norma_energie)
        : vehicleNormaEnergie != null ? String(vehicleNormaEnergie) : '',
    )
    setAlim(
      Array.isArray(stored?.alimentari)
        ? stored!.alimentari!.map((a) => ({ date: a.date || '', bon: a.bon || '', liters: String(a.liters ?? ''), lei: String(a.lei ?? ''), unit: a.unit === 'kWh' ? 'kWh' : 'l' as 'l' | 'kWh', receipt: a.receipt ?? null }))
        : [],
    )
    setAttachments(Array.isArray(stored?.attachments) ? stored!.attachments! : [])
    setEvents(
      Array.isArray(stored?.evenimente)
        ? stored!.evenimente!.map((e) => ({ name: e.name || '', start: e.start || '', end: e.end || e.start || '' }))
        : [],
    )
    setError('')
    setUrl((prev) => { if (prev) URL.revokeObjectURL(prev); return null })
    if (stored) load(false) // show the saved PDF immediately
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [vin])

  const setRow = (i: number, k: keyof AlimRow, v: string) =>
    setAlim((p) => p.map((a, idx) => (idx === i ? { ...a, [k]: v } : a)))
  const addRow = (unit: 'l' | 'kWh') => setAlim((p) => [...p, { date: periodMin, bon: '', liters: '', lei: '', unit, receipt: null }])
  const removeRow = (i: number) => setAlim((p) => p.filter((_, idx) => idx !== i))
  const setReceipt = (i: number, receipt: RouteSheetFile | null) =>
    setAlim((p) => p.map((a, idx) => (idx === i ? { ...a, receipt } : a)))

  // Upload a bon (image/PDF) for one Alimentare line → stored in Spaces, key kept
  // on the row and persisted with the sheet on Generate.
  const uploadReceipt = async (i: number, file: File) => {
    if (!vin) return
    setBusyReceipt(i)
    try {
      const res = await foiParcursApi.uploadRouteSheetFile(vin, year, month, 'receipt', file)
      setReceipt(i, res.file)
    } catch (e: any) {
      toast.error(e?.data?.error || e?.message || 'Încărcarea a eșuat')
    } finally {
      setBusyReceipt(null)
    }
  }
  // Foaie-level related files — stored immediately (independent of Generate).
  const uploadAttachment = async (file: File) => {
    if (!vin) return
    setBusyAttach(true)
    try {
      const res = await foiParcursApi.uploadRouteSheetFile(vin, year, month, 'attachment', file)
      setAttachments((p) => [...p, res.file])
    } catch (e: any) {
      toast.error(e?.data?.error || e?.message || 'Încărcarea a eșuat')
    } finally {
      setBusyAttach(false)
    }
  }
  const removeAttachment = async (key: string) => {
    if (!vin) return
    try {
      const res = await foiParcursApi.deleteRouteSheetAttachment(vin, year, month, key)
      setAttachments(res.attachments ?? [])
    } catch (e: any) {
      toast.error(e?.data?.error || e?.message || 'Ștergerea a eșuat')
    }
  }
  // Entries carry their original index so the two sections can edit the shared list.
  const fuelEntries = alim.map((a, i) => ({ a, i })).filter((x) => x.a.unit !== 'kWh')
  const energyEntries = alim.map((a, i) => ({ a, i })).filter((x) => x.a.unit === 'kWh')
  const consumSection = (kind: 'l' | 'kWh', entries: { a: AlimRow; i: number }[], normaVal: string, setNormaVal: (v: string) => void, vehicleHasNorma: boolean) => {
    const isE = kind === 'kWh'
    return (
      <>
        {/* Normă — only prompt for it when the car profile (CarPark) doesn't already
            carry one; otherwise the stored/profile value is used silently. */}
        {!vehicleHasNorma && (
          <div className="space-y-1.5">
            <Label className="text-xs">{isE ? 'Normă energie (kWh/100 km)' : 'Normă consum (l/100 km)'}</Label>
            <Input type="number" step="0.1" value={normaVal} onChange={(e) => setNormaVal(e.target.value)} placeholder={isE ? 'ex. 17.5' : 'ex. 6.5'} />
          </div>
        )}
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Label className="text-xs">{isE ? 'Încărcări' : 'Alimentări'}</Label>
            <Button type="button" variant="outline" size="sm" onClick={() => addRow(kind)}>
              <Plus className="mr-1 h-3.5 w-3.5" /> Adaugă
            </Button>
          </div>
          {entries.length === 0 && <p className="text-xs text-muted-foreground">{isE ? 'Nicio încărcare. Adaugă bonurile de energie.' : 'Nicio alimentare. Adaugă bonurile de combustibil.'}</p>}
          {entries.map(({ a, i }) => (
            <div key={i} className="space-y-1.5 rounded-md border p-2">
              <div className="grid grid-cols-2 gap-1.5">
                <Input type="date" className="h-9" value={a.date} onChange={(e) => setRow(i, 'date', e.target.value)} />
                <div className="flex justify-end">
                  <Button type="button" variant="ghost" size="icon" className="shrink-0" onClick={() => removeRow(i)} title="Elimină rândul">
                    <XIcon className="h-4 w-4" />
                  </Button>
                </div>
                <Input className="col-span-2 h-9" placeholder="Bon" value={a.bon} onChange={(e) => setRow(i, 'bon', e.target.value)} />
                <Input type="number" step="0.01" inputMode="decimal" className="h-9" placeholder={isE ? 'kWh' : 'Litri'} value={a.liters} onChange={(e) => setRow(i, 'liters', e.target.value)} />
                <Input type="number" step="0.01" inputMode="decimal" className="h-9" placeholder="Lei" value={a.lei} onChange={(e) => setRow(i, 'lei', e.target.value)} />
              </div>
              <div className="flex items-center gap-1.5">
                {busyReceipt === i ? (
                  <span className="inline-flex items-center gap-1 text-xs text-muted-foreground"><Loader2 className="h-3.5 w-3.5 animate-spin" /> Se încarcă…</span>
                ) : a.receipt ? (
                  <>
                    <a href={foiParcursApi.mediaUrl(a.receipt.key)} target="_blank" rel="noopener"
                      className="inline-flex min-w-0 flex-1 items-center gap-1 truncate text-xs text-primary hover:underline">
                      <Paperclip className="h-3.5 w-3.5 shrink-0" /> <span className="truncate">{a.receipt.filename}</span>
                    </a>
                    <Button type="button" variant="ghost" size="icon" className="h-8 w-8 shrink-0" onClick={() => setReceipt(i, null)} title="Elimină bonul">
                      <XIcon className="h-4 w-4" />
                    </Button>
                  </>
                ) : (
                  <FileButton label="Atașează bon" onPick={(f) => uploadReceipt(i, f)} disabled={!vin} />
                )}
              </div>
            </div>
          ))}
        </div>
      </>
    )
  }

  const setEventRow = (i: number, k: keyof EventRow, v: string) =>
    setEvents((p) => p.map((e, idx) => (idx === i ? { ...e, [k]: v } : e)))
  const addEvent = () => setEvents((p) => [...p, { name: '', start: '', end: '' }])
  const removeEvent = (i: number) => setEvents((p) => p.filter((_, idx) => idx !== i))
  const importEvent = (name: string, start: string, end: string) =>
    setEvents((p) => (p.some((e) => e.name === name && e.start === start) ? p : [...p, { name, start, end }]))

  const fileName = `foaie-parcurs-${vin}-${year}-${String(month).padStart(2, '0')}.pdf`

  // Some browsers (or a user setting / extension) refuse to render PDFs inline and
  // download them instead — the <iframe> then shows the browser's blocked glyph
  // rather than the document. navigator.pdfViewerEnabled === false is exactly that
  // case; fall back to a download prompt so the preview doesn't look broken.
  // (undefined ⇒ older browser without the API ⇒ keep trying the inline viewer.)
  const pdfInlineBlocked = typeof navigator !== 'undefined' && navigator.pdfViewerEnabled === false

  return (
    <Dialog open={!!vin} onOpenChange={(o) => { if (!o) onClose() }}>
      <DialogContent showCloseButton={false} className="w-[95vw] max-w-[1120px] sm:max-w-[1120px] max-h-[92vh] overflow-hidden flex flex-col">
        <DialogHeader>
          <DialogTitle className="pr-12">Foaie de parcurs — <span className="font-mono text-sm">{vin}</span></DialogTitle>
        </DialogHeader>
        <button type="button" onClick={onClose} aria-label="Închide"
          className="absolute right-3 top-3 rounded-md p-2 text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <XIcon className="h-5 w-5" />
        </button>

        <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 overflow-y-auto md:grid-cols-[380px_1fr] md:overflow-hidden">
          {/* Left: user-entered fuel inputs */}
          <div className="space-y-3 md:overflow-y-auto md:pr-1">
            {usesTank && consumSection('l', fuelEntries, norma, setNorma, vehicleNorma != null)}
            {usesBatt && consumSection('kWh', energyEntries, normaEnergie, setNormaEnergie, vehicleNormaEnergie != null)}

            {/* Evenimente — tie Comodat sessions to promo events (AI). Import from
                the HR calendar (period) or add manually. */}
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Label className="text-xs">Evenimente (promovare)</Label>
                <div className="flex shrink-0 gap-1.5">
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <Button type="button" variant="outline" size="sm" disabled={!periodEvents.length}
                        title={periodEvents.length ? undefined : 'Niciun eveniment în această lună'}>
                        <Search className="mr-1 h-3.5 w-3.5" /> Din evenimente
                      </Button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end" className="max-h-[240px] overflow-y-auto">
                      {periodEvents.map((e) => (
                        <DropdownMenuItem key={e.id} onClick={() => importEvent(e.name, e.start_date, e.end_date)}>
                          <span className="truncate">{e.name}</span>
                          <span className="ml-2 text-xs text-muted-foreground">{e.start_date}{e.end_date && e.end_date !== e.start_date ? `–${e.end_date}` : ''}</span>
                        </DropdownMenuItem>
                      ))}
                    </DropdownMenuContent>
                  </DropdownMenu>
                  <Button type="button" variant="outline" size="sm" onClick={addEvent}>
                    <Plus className="mr-1 h-3.5 w-3.5" /> Adaugă
                  </Button>
                </div>
              </div>
              {events.length === 0 && <p className="text-xs text-muted-foreground">Fără evenimente. O cursă se leagă de un eveniment doar dacă data ei e în intervalul evenimentului.</p>}
              {events.map((e, i) => (
                <div key={i} className="space-y-1.5 rounded-md border p-2">
                  <div className="flex items-center gap-1.5">
                    <Input className="h-9 min-w-0 flex-1" placeholder="Nume eveniment" value={e.name} onChange={(ev) => setEventRow(i, 'name', ev.target.value)} />
                    <Button type="button" variant="ghost" size="icon" className="shrink-0" onClick={() => removeEvent(i)} title="Elimină evenimentul">
                      <XIcon className="h-4 w-4" />
                    </Button>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Input type="date" className="h-9 min-w-0 flex-1" title="Început" value={e.start} onChange={(ev) => setEventRow(i, 'start', ev.target.value)} />
                    <span className="shrink-0 text-xs text-muted-foreground">–</span>
                    <Input type="date" className="h-9 min-w-0 flex-1" title="Sfârșit" min={e.start || undefined} value={e.end} onChange={(ev) => setEventRow(i, 'end', ev.target.value)} />
                  </div>
                </div>
              ))}
            </div>

            {/* Fișiere atașate — any related files (contract scans, anexe, etc.).
                Stored immediately; included in the per-car "download all" ZIP. */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <Label className="text-xs">Fișiere atașate</Label>
                {busyAttach
                  ? <span className="inline-flex items-center gap-1 text-xs text-muted-foreground"><Loader2 className="h-3.5 w-3.5 animate-spin" /> Se încarcă…</span>
                  : <FileButton label="Adaugă fișier" onPick={uploadAttachment} disabled={!vin} />}
              </div>
              {attachments.length === 0 && <p className="text-xs text-muted-foreground">Fără fișiere. Adaugă documente legate de această foaie (imagini/PDF).</p>}
              {attachments.map((f) => (
                <div key={f.key} className="flex items-center gap-1.5">
                  <a href={foiParcursApi.mediaUrl(f.key)} target="_blank" rel="noopener"
                    className="inline-flex flex-1 min-w-0 items-center gap-1 text-xs text-primary hover:underline">
                    <Paperclip className="h-3.5 w-3.5 shrink-0" /> <span className="truncate">{f.filename}</span>
                  </a>
                  <Button type="button" variant="ghost" size="icon" className="h-8 w-8 shrink-0" onClick={() => removeAttachment(f.key)} title="Șterge fișierul">
                    <XIcon className="h-4 w-4" />
                  </Button>
                </div>
              ))}
            </div>

            {finalized && (
              <div className="flex flex-wrap items-center gap-2 rounded border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-800 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                <Lock className="h-4 w-4 shrink-0" />
                <span className="flex-1">Foaie finalizată (blocată){stored?.finalized_by_name ? ` de ${stored.finalized_by_name}` : ''}. Deblocheaz-o pentru a regenera sau modifica.</span>
                {canUnlock && vin && (
                  <Button size="sm" variant="outline" className="h-7"
                    onClick={() => onUnlock?.(vin, year, month)}>
                    <LockOpen className="mr-1.5 h-3.5 w-3.5" /> Deblochează
                  </Button>
                )}
              </div>
            )}
            <Button className="w-full" onClick={() => load(true)} disabled={loading || finalized}>
              <Sparkles className="mr-1.5 h-4 w-4" /> {finalized ? 'Blocată (finalizată)' : url ? 'Regenerează' : 'Generează'}
            </Button>
            {error && <div className="text-sm text-red-600">{error}</div>}
          </div>

          {/* Right: PDF preview — inline on desktop only; mobile opens it in a pop-up. */}
          <div className="hidden min-h-[60vh] overflow-hidden rounded border bg-muted/20 md:block">
            {loading ? (
              <div className="flex h-[60vh] items-center justify-center gap-2 text-muted-foreground">
                <Loader2 className="h-5 w-5 animate-spin" /> Se generează documentul cu AI…
              </div>
            ) : url ? (
              pdfInlineBlocked ? (
                <div className="flex h-[60vh] flex-col items-center justify-center gap-3 px-6 text-center">
                  <FileText className="h-10 w-10 text-muted-foreground" />
                  <p className="text-sm text-muted-foreground">
                    Previzualizarea PDF nu e disponibilă în acest browser. Descarcă documentul pentru a-l vedea.
                  </p>
                  <a href={url} download={fileName}>
                    <Button><Download className="mr-1.5 h-4 w-4" /> Descarcă PDF</Button>
                  </a>
                </div>
              ) : (
                <iframe src={url} title="Foaie de parcurs" className="h-[60vh] w-full" />
              )
            ) : (
              <div className="flex h-[60vh] items-center justify-center px-6 text-center text-sm text-muted-foreground">
                Completează normă/alimentări (opțional) și apasă „Generează”.
              </div>
            )}
          </div>
        </div>

        <DialogFooter className="flex-row justify-end gap-2">
          {url && !loading && (
            <>
              <Button type="button" variant="outline" className="md:hidden" onClick={() => setPdfOpen(true)}>
                <FileText className="mr-1.5 h-4 w-4" /> Vezi PDF
              </Button>
              <a href={url} download={fileName}>
                <Button><Download className="mr-1.5 h-4 w-4" /> Descarcă PDF</Button>
              </a>
            </>
          )}
        </DialogFooter>
      </DialogContent>

      {/* Mobile PDF viewer — opened from the "Vezi PDF" footer button. */}
      <Dialog open={pdfOpen} onOpenChange={setPdfOpen}>
        <DialogContent className="h-[90vh] w-[95vw] max-w-3xl overflow-hidden p-0">
          <DialogHeader className="sr-only"><DialogTitle>Foaie de parcurs — {vin}</DialogTitle></DialogHeader>
          {url && (pdfInlineBlocked ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center">
              <FileText className="h-10 w-10 text-muted-foreground" />
              <p className="text-sm text-muted-foreground">
                Previzualizarea PDF nu e disponibilă în acest browser. Descarcă documentul pentru a-l vedea.
              </p>
              <a href={url} download={fileName}>
                <Button><Download className="mr-1.5 h-4 w-4" /> Descarcă PDF</Button>
              </a>
            </div>
          ) : (
            <iframe src={url} title="Foaie de parcurs" className="h-full w-full" />
          ))}
        </DialogContent>
      </Dialog>
    </Dialog>
  )
}

// ── Sesiuni Driving Tab — TD sessions (historical record) ──
// sessionStatus/SessionStatusKey now live in ./sessionStatus.ts (shared with
// CalendarTab — keeping them here would make index.tsx → CalendarTab.tsx →
// index.tsx a circular import).
export { sessionStatus, type SessionStatusKey }

/** Export modal for the Parcurs history: pick a period (quick presets or a
 *  custom from–to) and optionally a single car, then download the session list
 *  as .xlsx or the contract PDFs as a .zip. Downloads go through authenticated
 *  GET links (session cookie), so a plain anchor click suffices. */
function ExportDialog({
  open, onOpenChange, companyId, vehicles, brand, from, to, vin, setFrom, setTo, setVin,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  companyId: number
  vehicles: FpVehicle[]
  brand: string
  from: string
  to: string
  vin: string
  setFrom: (v: string) => void
  setTo: (v: string) => void
  setVin: (v: string) => void
}) {
  const pad = (n: number) => String(n).padStart(2, '0')
  const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  const setThisMonth = () => {
    const d = new Date()
    setFrom(ymd(new Date(d.getFullYear(), d.getMonth(), 1)))
    setTo(ymd(d))
  }
  const setLastMonth = () => {
    const d = new Date()
    setFrom(ymd(new Date(d.getFullYear(), d.getMonth() - 1, 1)))
    setTo(ymd(new Date(d.getFullYear(), d.getMonth(), 0)))
  }

  const carOptions = vehicles.filter(
    (v) => (!companyId || v.company_id === companyId) && (!brand || v.brand === brand),
  )
  const params = {
    company_id: companyId || undefined,
    date_from: from || undefined,
    date_to: to || undefined,
    vin: vin !== 'all' ? vin : undefined,
  }
  const download = (url: string) => {
    const a = document.createElement('a')
    a.href = url
    a.rel = 'noopener'
    document.body.appendChild(a)
    a.click()
    a.remove()
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader><DialogTitle>Export sesiuni</DialogTitle></DialogHeader>
        <div className="space-y-4">
          <div className="space-y-2">
            <Label className="text-xs">Perioadă</Label>
            <div className="flex gap-2">
              <Button type="button" size="sm" variant="outline" onClick={setThisMonth}>Luna aceasta</Button>
              <Button type="button" size="sm" variant="outline" onClick={setLastMonth}>Luna trecută</Button>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <Label className="text-xs">De la</Label>
                <Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">Până la</Label>
                <Input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
              </div>
            </div>
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">Mașină</Label>
            <Select value={vin} onValueChange={setVin}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Toate mașinile</SelectItem>
                {carOptions.map((v) => (
                  <SelectItem key={v.id} value={v.vin}>
                    {[v.mark, v.model].filter(Boolean).join(' ')} — {v.registration_number || v.vin}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>
        <DialogFooter className="flex-col sm:flex-row gap-2">
          <Button variant="outline" className="w-full sm:w-auto" onClick={() => download(foiParcursApi.getExportXlsxUrl(params))}>
            <FileSpreadsheet className="mr-1.5 h-4 w-4" /> Export Excel
          </Button>
          <Button className="w-full sm:w-auto" onClick={() => download(foiParcursApi.getExportContractsZipUrl(params))}>
            <FileText className="mr-1.5 h-4 w-4" /> Export contracte (ZIP)
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// Toggleable columns for the Sesiuni Driving table (show/hide via the Columns menu).
const SESSION_COLUMNS = [
  { key: 'date', label: 'Data' },
  { key: 'status', label: 'Status' },
  { key: 'company', label: 'Companie' },
  { key: 'vehicle', label: 'Vehicul' },
  { key: 'client', label: 'Client' },
  { key: 'clientCompany', label: 'Companie client' },
  { key: 'consilier', label: 'Consilier' },
  { key: 'km', label: 'KM plecare-sosire' },
  { key: 'kmDone', label: 'KM realizați' },
  { key: 'return', label: 'Retur' },
] as const
type SessionColumnKey = (typeof SESSION_COLUMNS)[number]['key']

export function SessionsTab({ companyId, brand, onActivate, onReturn, toolbarSlot, driveType = 'all', onDriveTypeChange, documentType = 'sales', correctSession = null, onCorrectConsumed }: { companyId: number; brand: string; onActivate?: (id: number) => void; onReturn?: (id: number) => void; toolbarSlot?: HTMLElement | null; driveType?: 'all' | 'client' | 'internal'; onDriveTypeChange?: (v: 'all' | 'client' | 'internal') => void; documentType?: DocType; correctSession?: number | null; onCorrectConsumed?: () => void }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const user = useAuthStore((s) => s.user)
  const now = new Date()
  const [allocatingContract, setAllocatingContract] = useState<FoiContract | null>(null)
  const [expandedRow, setExpandedRow] = useState<number | null>(null)
  const [extending, setExtending] = useState<FoiContract | null>(null)
  const [historySession, setHistorySession] = useState<FoiContract | null>(null)
  const extendMutation = useMutation({
    mutationFn: (vars: { id: number; return_datetime: string }) =>
      foiParcursApi.extendReturn(vars.id, { return_datetime: vars.return_datetime }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] })
      setExtending(null)
    },
    onError: (e: any) => toast.error(e?.data?.error || e?.message || 'Prelungirea a eșuat'),
  })
  const [correcting, setCorrecting] = useState<FoiContract | null>(null)
  const correctMutation = useMutation({
    mutationFn: (vars: { id: number; data: CorrectionPayload }) => foiParcursApi.correctSession(vars.id, vars.data),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] }); setCorrecting(null) },
    onError: (e: any) => toast.error(e?.data?.error || e?.message || 'Corectarea a eșuat'),
  })
  // Admin-only cleaning: flip a session between internal (company) and external
  // (client) to fix a mis-marked row. Flag-only, so a mis-click is one flip back.
  const driveTypeMutation = useMutation({
    mutationFn: (vars: { id: number; isInternal: boolean }) => foiParcursApi.setDriveType(vars.id, vars.isInternal),
    onSuccess: (_res, vars) => {
      queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] })
      toast.success(vars.isInternal ? 'Sesiune marcată ca internă' : 'Sesiune marcată ca externă')
    },
    onError: (e: any) => toast.error(e?.data?.error || e?.message || 'Schimbarea tipului a eșuat'),
  })
  // Undo a mistaken gap absorb: bring a soft-superseded internal drive back into
  // the foaie (its gap reappears). Blocked (423) if the car-month is finalized.
  const restoreAbsorbedMutation = useMutation({
    mutationFn: (id: number) => foiParcursApi.restoreAbsorbed(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] })
      queryClient.invalidateQueries({ queryKey: ['fp-route-sheets'] })
      toast.success('Sesiune restaurată în foaie')
    },
    onError: (e: any) => toast.error(e?.data?.error || e?.message || 'Restaurarea a eșuat'),
  })
  const [search, setSearch] = useState('')
  const [filterVin, setFilterVin] = useState<string>('all')
  const [filterStatus, setFilterStatus] = useState<string>('all')
  const [filterMonth, setFilterMonth] = useState<string>('all')
  const [filterYear, setFilterYear] = useState<string>('all')
  // Session view: Active (non-finalised, default) · Arhivate (finalised) · Toate (both).
  const [sessionView, setSessionView] = useState<'active' | 'archived' | 'all'>('active')
  const [showFilters, setShowFilters] = useState(false) // the Vehicle/Status/Month/Year filters live under a filter icon
  // Persisted per-user column visibility (all shown by default). Mirrors StockTab.
  const [visibleColKeys, setVisibleColKeys] = usePersistentState<SessionColumnKey[]>('fp.sessionCols.v5', SESSION_COLUMNS.map((c) => c.key))
  const visibleCols = React.useMemo(() => new Set(visibleColKeys), [visibleColKeys])
  const [showColMenu, setShowColMenu] = useState(false)
  const colVisible = (k: SessionColumnKey) => visibleCols.has(k)
  const visibleColCount = SESSION_COLUMNS.filter((c) => visibleCols.has(c.key)).length
  const toggleSessionCol = (key: SessionColumnKey) =>
    setVisibleColKeys((prev) => prev.includes(key)
      ? prev.filter((k) => k !== key)
      : SESSION_COLUMNS.map((c) => c.key).filter((k) => k === key || prev.includes(k)))
  const resetSessionCols = () => setVisibleColKeys(SESSION_COLUMNS.map((c) => c.key))
  const [sortBy, setSortBy] = useState('departure_datetime')
  const [sortDir, setSortDir] = useState('DESC')

  // ── Export modal ──
  const [exportOpen, setExportOpen] = useState(false)
  const [expFrom, setExpFrom] = useState('')
  const [expTo, setExpTo] = useState('')
  const [expVin, setExpVin] = useState('all')

  const isAdmin = ['admin', 'superadmin'].includes((user?.role_name ?? '').toLowerCase())
  // "Corectează" is gated by the role matrix (test_drive.contracts.correct); admins
  // bypass. Default-deny to match the backend decorator — absent grant → hidden.
  const canCorrect = isAdmin || !!user?.permissions?.['test_drive.contracts.correct']
  // "Marchează ca intern/extern" is gated by the role matrix
  // (test_drive.contracts.drive_type); admins bypass.
  const canChangeDriveType = isAdmin || !!user?.permissions?.['test_drive.contracts.drive_type']

  const { data, isLoading } = useQuery({
    queryKey: ['foi-contracts-all', companyId, documentType],
    queryFn: () =>
      foiParcursApi.getContracts({ company_id: companyId || undefined, per_page: 1000, sort_by: 'created_at', sort_dir: 'DESC', document_type: documentType }),
    staleTime: 30_000,
  })

  // Admin-only registration cleanup (delete) + reset a completed TD to 'driving'.
  const deleteContractMutation = useMutation({
    mutationFn: (id: number) => foiParcursApi.deleteContract(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] }),
  })
  const resetContractMutation = useMutation({
    mutationFn: (id: number) => foiParcursApi.resetContract(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] })
      queryClient.invalidateQueries({ queryKey: ['odometer-history'] })
    },
  })
  // Discard a PLANNED draft (any TD user — same gate as create). Only PLANNED
  // rows are eligible; the backend 409s otherwise.
  const discardMutation = useMutation({
    mutationFn: (id: number) => foiParcursApi.discardTestDrive(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] }),
  })

  // Start a PLANNED *internal* draft → FILLED (no signature/PDF — the internal
  // counterpart to the customer activate form). The km plecare is captured now.
  const [startingInternal, setStartingInternal] = useState<FoiContract | null>(null)
  const startInternalMutation = useMutation({
    mutationFn: ({ id, odometer_start }: { id: number; odometer_start: number }) =>
      foiParcursApi.startInternalSession(id, { odometer_start }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] })
      setStartingInternal(null)
    },
  })

  // Vehicles → vin→brand map, so contracts can be filtered by the selected brand
  const { data: vehiclesData } = useQuery({
    queryKey: ['fp-vehicles', documentType],
    queryFn: () => foiParcursApi.getVehicles(true, documentType),
    staleTime: 30_000,
  })
  const vehiclesList = vehiclesData?.vehicles ?? []
  const vinBrand = new Map(vehiclesList.map((v) => [v.vin, v.brand]))
  const vinVehicle = new Map(vehiclesList.map((v) => [v.vin, v]))

  const allContracts = data?.contracts ?? []
  // Deep-link target: open the Corectează modal for ?correctSession=<id> once the
  // contracts load, and filter to its car so it's visible behind the modal.
  const correctOpenedRef = useRef<number | null>(null)
  useEffect(() => {
    if (!correctSession || correctOpenedRef.current === correctSession || !allContracts.length) return
    const c = allContracts.find((x) => x.id === correctSession)
    if (c) {
      correctOpenedRef.current = correctSession
      setFilterVin(c.vin)
      setCorrecting(c)
      // Clear the parent's deep-link state so switching tabs and returning
      // doesn't re-open the modal (this tab remounts, resetting the local ref).
      onCorrectConsumed?.()
    }
  }, [correctSession, allContracts]) // eslint-disable-line react-hooks/exhaustive-deps

  // Apply filters
  const filtered = allContracts.filter((c) => {
    if (c.route_type !== 'TD') return false
    // Client vs internal drive filter (from the header toggle).
    if (driveType === 'client' && c.is_internal) return false
    if (driveType === 'internal' && !c.is_internal) return false
    // Session view: Active = live sessions; Arhivate = finalised + Ratate (no-shows,
    // which are archived once past their grace window); Toate = both.
    const _skey = sessionStatus(c).key
    const _isArchived = _skey === 'finalizat' || _skey === 'ratat'
    if (sessionView === 'active' && _isArchived) return false
    if (sessionView === 'archived' && !_isArchived) return false
    if (brand && vinBrand.get(c.vin) !== brand) return false
    if (filterVin !== 'all' && c.vin !== filterVin) return false
    if (filterStatus !== 'all' && sessionStatus(c).key !== filterStatus) return false
    if (filterMonth !== 'all' && c.month != null && String(c.month) !== filterMonth) return false
    if (filterYear !== 'all' && c.year != null && String(c.year) !== filterYear) return false
    if (search) {
      const q = search.trim().toLowerCase()
      // Include the vehicle mark + brand + model + plate so searching by the car name
      // works — the row shows the car, but these fields weren't in the haystack, so a
      // query that leads with the make returned nothing. Token-split (AND) so word
      // order and extra spaces don't matter.
      const _vh = vinVehicle.get(c.vin)
      const haystack = `${c.vin} ${c.client_name || ''} ${c.driver_name || ''} ${c.company_name || ''} ${c.itinerary || ''} ${c.advisor_name || ''} ${_vh?.mark || ''} ${_vh?.brand || ''} ${_vh?.model || ''} ${_vh?.registration_number || ''}`.toLowerCase()
      if (!q.split(/\s+/).every((t) => haystack.includes(t))) return false
    }
    return true
  })

  // Sort
  const sortVal = (c: FoiContract): string | number => {
    if (sortBy === 'departure_datetime') return c.departure_datetime || c.created_at || ''
    // KM realizați is computed (end − start); only finalised rows have it.
    if (sortBy === 'km_realizat') return sessionStatus(c).key === 'finalizat' && c.km_end != null && c.km_start != null ? c.km_end - c.km_start : -1
    return ((c as any)[sortBy] ?? '') as string | number
  }
  const sorted = [...filtered].sort((a, b) => {
    const aVal = sortVal(a)
    const bVal = sortVal(b)
    const cmp = typeof aVal === 'number' && typeof bVal === 'number'
      ? aVal - bVal
      : String(aVal).localeCompare(String(bVal))
    return sortDir === 'ASC' ? cmp : -cmp
  })

  const toggleSort = (col: string) => {
    if (sortBy === col) setSortDir((d) => (d === 'ASC' ? 'DESC' : 'ASC'))
    else { setSortBy(col); setSortDir('ASC') }
  }

  const countBy = (k: SessionStatusKey) => filtered.filter((c) => sessionStatus(c).key === k).length
  const planificatCount = countBy('planificat')
  const finalizatCount = countBy('finalizat')
  const drivingCount = countBy('driving')
  const intarziatCount = countBy('intarziat')
  const nealocatCount = countBy('nealocat')

  // Unique VINs for filter
  const uniqueVins = [...new Set(allContracts.map((c) => c.vin))].sort()

  const filtersActive = filterVin !== 'all' || filterStatus !== 'all' || filterMonth !== 'all' || filterYear !== 'all'
  // Vehicle/Status/Month/Year live under a filter icon on the right (see below).
  const filterControls = (
    <>
      <Select value={filterVin} onValueChange={setFilterVin}>
        <SelectTrigger className="h-8 w-full text-xs"><SelectValue /></SelectTrigger>
        <SelectContent>
          <SelectItem value="all">Toate mașinile</SelectItem>
          {uniqueVins.map((vin) => {
            const v = vinVehicle.get(vin)
            const name = v ? [v.brand || v.mark, v.model].filter(Boolean).join(' ') : ''
            return (
              <SelectItem key={vin} value={vin}>
                <div className="leading-tight">
                  <div>{name || `${vin.slice(0, 12)}...`}</div>
                  <div className="font-mono text-[10px] text-muted-foreground">...{vin.slice(-6)}</div>
                </div>
              </SelectItem>
            )
          })}
        </SelectContent>
      </Select>
      <Select value={filterStatus} onValueChange={setFilterStatus}>
        <SelectTrigger className="h-8 w-full text-xs"><SelectValue /></SelectTrigger>
        <SelectContent>
          <SelectItem value="all">Toate stările</SelectItem>
          <SelectItem value="planificat">Planificat</SelectItem>
          <SelectItem value="finalizat">Finalizat</SelectItem>
          <SelectItem value="driving">În desfășurare</SelectItem>
          <SelectItem value="intarziat">Întârziat</SelectItem>
          <SelectItem value="nealocat">Nealocat</SelectItem>
        </SelectContent>
      </Select>
      <Select value={filterMonth} onValueChange={setFilterMonth}>
        <SelectTrigger className="h-8 w-full text-xs"><SelectValue /></SelectTrigger>
        <SelectContent>
          <SelectItem value="all">Toate lunile</SelectItem>
          {Array.from({ length: 12 }, (_, i) => (
            <SelectItem key={i + 1} value={String(i + 1)}>
              {new Date(2024, i).toLocaleString('ro-RO', { month: 'long' })}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select value={filterYear} onValueChange={setFilterYear}>
        <SelectTrigger className="h-8 w-full text-xs"><SelectValue /></SelectTrigger>
        <SelectContent>
          <SelectItem value="all">Toți anii</SelectItem>
          {Array.from({ length: 5 }, (_, i) => {
            const y = now.getFullYear() - 2 + i
            return <SelectItem key={y} value={String(y)}>{y}</SelectItem>
          })}
        </SelectContent>
      </Select>
    </>
  )
  const toolbar = (
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant="outline">{filtered.length} sesiuni</Badge>
        {planificatCount > 0 && <Badge className="bg-indigo-600">{planificatCount} planificate</Badge>}
        {finalizatCount > 0 && <Badge className="bg-green-600">{finalizatCount} finalizate</Badge>}
        {drivingCount > 0 && <Badge className="bg-blue-600">{drivingCount} în desfășurare</Badge>}
        {intarziatCount > 0 && <Badge className="bg-red-600">{intarziatCount} întârziate</Badge>}
        {nealocatCount > 0 && <Badge variant="outline">{nealocatCount} nealocate</Badge>}
      </div>
      {onDriveTypeChange && <DriveTypeToggle value={driveType} onChange={onDriveTypeChange} />}
      <div className="flex h-8 shrink-0 gap-0.5 rounded-lg bg-muted p-0.5">
        {([['active', 'Active'], ['archived', 'Arhivate'], ['all', 'Toate']] as const).map(([v, label]) => (
          <button
            key={v}
            type="button"
            onClick={() => setSessionView(v)}
            className={cn('rounded-md px-3 text-xs font-medium transition-colors', sessionView === v ? 'bg-background text-foreground shadow-sm' : 'text-muted-foreground')}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="relative">
        <Button size="sm" variant="outline" className="relative h-8 w-8 p-0" title="Filtre" aria-label="Filtre" onClick={() => setShowFilters(!showFilters)}>
          <Filter className="h-4 w-4" />
          {filtersActive && <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-primary" />}
        </Button>
        {showFilters && (
          <div className="absolute left-0 z-10 mt-1 w-56 space-y-2 rounded-md border bg-popover p-3 shadow-md">
            {filterControls}
            {filtersActive && (
              <button type="button" className="w-full rounded px-1 py-1 text-left text-xs text-muted-foreground hover:bg-accent" onClick={() => { setFilterVin('all'); setFilterStatus('all'); setFilterMonth('all'); setFilterYear('all') }}>
                Resetează filtrele
              </button>
            )}
          </div>
        )}
      </div>
      <div className="min-w-[180px] max-w-xs flex-1">
        <SearchInput value={search} onChange={setSearch} placeholder="Caută VIN, client, traseu..." />
      </div>
    </div>
  )

  return (
    <div className="space-y-4">
      {toolbarSlot ? createPortal(toolbar, toolbarSlot) : toolbar}

      <ExportDialog
        open={exportOpen}
        onOpenChange={setExportOpen}
        companyId={companyId}
        vehicles={vehiclesData?.vehicles ?? []}
        brand={brand}
        from={expFrom}
        to={expTo}
        vin={expVin}
        setFrom={setExpFrom}
        setTo={setExpTo}
        setVin={setExpVin}
      />

      {/* Table */}
      {isLoading ? (
        <TableSkeleton rows={8} columns={9} />
      ) : !sorted.length ? (
        <EmptyState
          icon={<FileText className="h-10 w-10" />}
          title="No contracts found"
          description={allContracts.length ? 'Try adjusting your filters.' : 'Generate and save a batch from the Foi de Parcurs tab first.'}
        />
      ) : (
        <Card className="overflow-hidden py-0">
          <Table>
            <TableHeader>
              <TableRow>
                {colVisible('date') && <SortableHeader col="departure_datetime" label="Date" current={sortBy} dir={sortDir} toggle={toggleSort} />}
                {colVisible('status') && <SortableHeader col="status" label="Status" current={sortBy} dir={sortDir} toggle={toggleSort} />}
                {colVisible('company') && <TableHead>Company</TableHead>}
                {colVisible('vehicle') && <SortableHeader col="vin" label="Vehicle" current={sortBy} dir={sortDir} toggle={toggleSort} />}
                {colVisible('client') && <TableHead>Client</TableHead>}
                {colVisible('clientCompany') && <TableHead>Companie client</TableHead>}
                {colVisible('consilier') && <TableHead>Consilier</TableHead>}
                {colVisible('km') && <SortableHeader col="km_start" label="KM plecare-sosire" current={sortBy} dir={sortDir} toggle={toggleSort} />}
                {colVisible('kmDone') && <SortableHeader col="km_realizat" label="KM realizați" current={sortBy} dir={sortDir} toggle={toggleSort} />}
                {colVisible('return') && <TableHead>Return</TableHead>}
                <TableHead>
                  <div className="flex items-center justify-between gap-2">
                    <span>Actions</span>
                    <div className="relative">
                      <button type="button" title="Coloane vizibile" aria-label="Coloane vizibile" onClick={() => setShowColMenu(!showColMenu)} className="text-muted-foreground transition-colors hover:text-foreground">
                        <Columns3 className="h-4 w-4" />
                      </button>
                      {showColMenu && (
                        <div className="absolute right-0 top-full z-20 mt-1 w-48 rounded-md border bg-popover p-2 text-left font-normal normal-case shadow-md">
                          <p className="px-1 pb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Coloane vizibile</p>
                          {SESSION_COLUMNS.map((c) => (
                            <label key={c.key} className="flex cursor-pointer items-center gap-2 py-1 text-sm">
                              <input type="checkbox" checked={visibleCols.has(c.key)} onChange={() => toggleSessionCol(c.key)} className="rounded" />
                              {c.label}
                            </label>
                          ))}
                          <div className="mt-1 border-t pt-1">
                            <button type="button" className="w-full rounded px-1 py-1 text-left text-xs text-muted-foreground hover:bg-accent" onClick={resetSessionCols}>
                              Resetează la implicit
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sorted.map((c) => {
                const isExpanded = expandedRow === c.id
                const ss = sessionStatus(c)
                const u = fuelUnit(c.fuel_tank_capacity_liters > 100 ? 'Electric' : undefined)
                const dur = fmtDuration(c.departure_datetime, c.return_datetime)
                return (
                  <React.Fragment key={c.id}>
                    <TableRow
                      className={`cursor-pointer hover:bg-muted/40 ${ss.rowClass}`}
                      onClick={() => setExpandedRow(isExpanded ? null : c.id)}
                    >
                      {colVisible('date') && <TableCell className="text-xs whitespace-nowrap">
                        {c.departure_datetime
                          ? naiveDate(c.departure_datetime)!.toLocaleDateString('ro-RO', { day: '2-digit', month: 'short', year: 'numeric' })
                          : new Date(c.created_at).toLocaleDateString('ro-RO', { day: '2-digit', month: 'short', year: 'numeric' })}
                      </TableCell>}
                      {colVisible('status') && <TableCell>
                        <div className="flex items-center gap-1">
                          <Badge className={`text-xs ${ss.badgeClass}`}>{ss.label}</Badge>
                          {c.is_internal && (
                            <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                              Intern
                            </span>
                          )}
                          {c.absorbed_at && (
                            <span
                              className="shrink-0 rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-700 dark:bg-amber-950/40 dark:text-amber-300"
                              title={`Absorbită într-o redistribuire de gap${c.absorbed_by ? ' de ' + c.absorbed_by : ''} — ascunsă din foaie`}>
                              Absorbit
                            </span>
                          )}
                          <ModifiedBadge session={c} />
                        </div>
                      </TableCell>}
                      {colVisible('company') && <TableCell className="text-xs">{c.company_name || '—'}</TableCell>}
                      {colVisible('vehicle') && <TableCell className="text-xs">
                        {(() => {
                          const v = vinVehicle.get(c.vin)
                          const name = v ? [v.brand || v.mark, v.model].filter(Boolean).join(' ') : ''
                          return (
                            <div className="leading-tight">
                              <div className="font-medium">{name || `${c.vin.slice(0, 12)}...`}</div>
                              {v?.registration_number && <div className="text-muted-foreground font-mono text-[11px]">{v.registration_number}</div>}
                            </div>
                          )
                        })()}
                      </TableCell>}
                      {colVisible('client') && <TableCell><ClientCellContent c={c} hideCompany /></TableCell>}
                      {colVisible('clientCompany') && <TableCell className="text-xs">{clientCompanyCell(c)}</TableCell>}
                      {colVisible('consilier') && <TableCell className="text-xs">{c.advisor_name || '—'}</TableCell>}
                      {colVisible('km') && <TableCell className="text-xs whitespace-nowrap">
                        {(() => {
                          const v = vinVehicle.get(c.vin)
                          const floor = v?.mileage_floor ?? v?.odometer_km ?? null
                          // Planned sessions snapshot km_start at plan time; show the car's
                          // live odometer floor instead so the number reflects reality. Only a
                          // finalised session has a genuine end odometer → "..." otherwise.
                          const startKm = c.status === 'PLANNED' && floor != null ? Math.max(c.km_start ?? 0, floor) : c.km_start
                          const endKm = ss.key === 'finalizat' && c.km_end != null ? c.km_end : null
                          return `${startKm ?? '—'} - ${endKm ?? '...'}`
                        })()}
                      </TableCell>}
                      {colVisible('kmDone') && <TableCell className="text-xs whitespace-nowrap">
                        {ss.key === 'finalizat' && c.km_end != null && c.km_start != null ? `${c.km_end - c.km_start} km` : '...'}
                      </TableCell>}
                      {colVisible('return') && <TableCell className="text-xs whitespace-nowrap">
                        {c.return_datetime
                          ? naiveDate(c.return_datetime)!.toLocaleString('ro-RO', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
                          : '—'}
                      </TableCell>}
                      <TableCell onClick={(e) => e.stopPropagation()}>
                        <div className="flex items-center gap-1">
                          {c.status === 'PENDING' && (
                            <Button variant="outline" size="sm" onClick={() => setAllocatingContract(c)}>
                              <UserPlus className="mr-1 h-3.5 w-3.5" />
                              Allocate
                            </Button>
                          )}
                          {c.status === 'PLANNED' && (
                            <>
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => c.is_internal
                                  ? setStartingInternal(c)
                                  : (onActivate ? onActivate(c.id) : navigate(`/app/foi-parcurs/test-drive?activate=${c.id}`))}
                              >
                                <PlayCircle className="mr-1 h-3.5 w-3.5" />
                                Începe sesiunea
                              </Button>
                              <Button
                                variant="ghost"
                                size="sm"
                                className="text-destructive hover:text-destructive"
                                title="Renunță la planificare"
                                onClick={() => {
                                  if (confirm('Renunți la această sesiune planificată? Acțiunea nu poate fi anulată.')) {
                                    discardMutation.mutate(c.id)
                                  }
                                }}
                                disabled={discardMutation.isPending}
                              >
                                <XIcon className="h-4 w-4" />
                              </Button>
                            </>
                          )}
                          {c.status !== 'PENDING' && c.status !== 'PLANNED' && (
                            <a href={foiParcursApi.getContractPdfUrl(c.id, 'legal')} target="_blank" rel="noopener" title="Descarcă PDF">
                              <Button variant="ghost" size="sm">
                                <FileText className="h-4 w-4" />
                              </Button>
                            </a>
                          )}
                          {(ss.key === 'driving' || ss.key === 'intarziat') && (
                            onReturn ? (
                              <button
                                type="button"
                                className="inline-flex items-center gap-1 text-xs text-blue-600 hover:underline"
                                onClick={(e) => { e.stopPropagation(); onReturn(c.id) }}
                              >
                                <RotateCcw className="h-3.5 w-3.5" /> Retur
                              </button>
                            ) : (
                              <Link
                                to={`/app/foi-parcurs/test-drive/${c.id}/return`}
                                className="inline-flex items-center gap-1 text-xs text-blue-600 hover:underline"
                                onClick={(e) => e.stopPropagation()}
                              >
                                <RotateCcw className="h-3.5 w-3.5" /> Retur
                              </Link>
                            )
                          )}
                          {c.status === 'FILLED' && (
                            <button
                              type="button"
                              className="inline-flex items-center gap-1 text-xs text-amber-600 hover:underline"
                              title="Prelungește returul"
                              onClick={(e) => { e.stopPropagation(); setExtending(c) }}
                            >
                              <Clock className="h-3.5 w-3.5" /> Prelungește
                            </button>
                          )}
                          {isAdmin && c.route_type === 'TD' && ss.key !== 'nealocat' && ss.key !== 'planificat' && (
                            <Button
                              variant="ghost"
                              size="sm"
                              title="Reset la 'driving' (re-testare retur)"
                              onClick={() => {
                                if (confirm('Resetezi acest test drive la „driving”? Datele de retur se șterg.')) {
                                  resetContractMutation.mutate(c.id)
                                }
                              }}
                              disabled={resetContractMutation.isPending}
                            >
                              <RotateCcw className="h-4 w-4" />
                            </Button>
                          )}
                          {isAdmin && (
                            <Button
                              variant="ghost"
                              size="sm"
                              className="text-destructive hover:text-destructive"
                              title="Șterge înregistrarea (permanent)"
                              onClick={() => {
                                if (confirm('Ștergi definitiv această înregistrare? Acțiunea nu poate fi anulată.')) {
                                  deleteContractMutation.mutate(c.id)
                                }
                              }}
                              disabled={deleteContractMutation.isPending}
                            >
                              <Trash2 className="h-4 w-4" />
                            </Button>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                    {isExpanded && (
                      <TableRow className="bg-muted/30 border-l-4 border-l-primary/30">
                        <TableCell colSpan={visibleColCount + 1} className="px-6 py-4">
                          <div className="space-y-3">
                            {/* Session — the priority info */}
                            <div className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs sm:max-w-2xl">
                              <span className="text-muted-foreground">Client</span>
                              <span className="font-medium">
                                {c.client_name || 'Neatribuit'}
                                {c.client_phone && <span className="font-normal text-muted-foreground"> · {c.client_phone}</span>}
                              </span>
                              <span className="text-muted-foreground">Consilier</span>
                              <span>{c.advisor_name || '—'}</span>
                              <span className="text-muted-foreground">Interval</span>
                              <span>
                                {c.departure_datetime ? naiveDate(c.departure_datetime)!.toLocaleString('ro-RO') : '—'}
                                {' → '}
                                {c.return_datetime ? naiveDate(c.return_datetime)!.toLocaleString('ro-RO') : '—'}
                                {dur && <span className="text-muted-foreground"> · {dur}</span>}
                              </span>
                              <span className="text-muted-foreground">VIN</span>
                              <span className="font-mono">{c.vin}</span>
                              <span className="text-muted-foreground">Contract</span>
                              <span className="font-mono">{c.contract_id}</span>
                              <span className="text-muted-foreground">Creat</span>
                              <span>{new Date(c.created_at).toLocaleString('ro-RO')}</span>
                            </div>

                            {/* Fuel — secondary, one muted strip */}
                            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t pt-2 text-xs text-muted-foreground">
                              <span aria-hidden>⛽</span>
                              <span>Rezervor <span className="text-foreground">{c.fuel_tank_capacity_liters}{u}</span></span>
                              <span>·</span>
                              <span>Start→End <span className="text-foreground">{c.fuel_start_liters}→{c.fuel_end_liters}{u}</span></span>
                              <span>·</span>
                              <span>Consum <span className="font-medium text-foreground">{c.fuel_consumed_liters}{u}</span></span>
                              <span>·</span>
                              <span>Gauge <span className="text-foreground">{c.fuel_gauge_start_level} → {c.fuel_gauge_end_level}</span></span>
                            </div>
                          </div>
                          {/* Footer: history (always) + PDF downloads (not for a PENDING/PLANNED draft) */}
                          <div className="flex flex-wrap gap-2 mt-3 pt-3 border-t">
                            <Button variant="outline" size="sm" onClick={() => setHistorySession(c)}>
                              <History className="mr-1.5 h-3.5 w-3.5" />
                              Istoric
                            </Button>
                            {c.absorbed_at && (
                              <Button variant="outline" size="sm"
                                disabled={restoreAbsorbedMutation.isPending}
                                onClick={() => {
                                  if (confirm('Restaurezi această sesiune internă absorbită? Va reapărea în foaie și gap-ul redistribuit va reveni. KM-ul deja mutat pe client NU se anulează automat.'))
                                    restoreAbsorbedMutation.mutate(c.id)
                                }}
                                title="Restaurează sesiunea absorbită în foaie">
                                <ArrowLeftRight className="mr-1.5 h-3.5 w-3.5" />
                                Restaurează
                              </Button>
                            )}
                            {canCorrect && (
                              <Button variant="outline" size="sm"
                                onClick={() => sessionStatus(c).key === 'planificat'
                                  // A not-started draft is a full edit: client sessions open the
                                  // TestDriveForm, internal logs the slim InternalSessionForm. Already-
                                  // started/finished sessions use the light CorrectSessionDialog (both).
                                  ? navigate(c.is_internal ? `/app/foi-parcurs/internal?edit=${c.id}` : `/app/foi-parcurs/test-drive?edit=${c.id}`)
                                  : setCorrecting(c)}
                                title="Corectează">
                                <Pencil className="mr-1.5 h-3.5 w-3.5" />
                                Corectează
                              </Button>
                            )}
                            {canChangeDriveType && c.route_type === 'TD' && (
                              <Button variant="outline" size="sm"
                                disabled={driveTypeMutation.isPending}
                                onClick={() => {
                                  const toInternal = !c.is_internal
                                  const msg = toInternal
                                    ? 'Marchezi această sesiune ca INTERNĂ? Datele clientului rămân salvate, dar ascunse din vizualizarea internă (poți reveni oricând).'
                                    : 'Marchezi această sesiune ca EXTERNĂ (client)?'
                                  if (confirm(msg)) driveTypeMutation.mutate({ id: c.id, isInternal: toInternal })
                                }}
                                title={c.is_internal ? 'Marchează sesiunea ca externă (client)' : 'Marchează sesiunea ca internă (condusă intern)'}>
                                <ArrowLeftRight className="mr-1.5 h-3.5 w-3.5" />
                                {c.is_internal ? 'Marchează ca extern' : 'Marchează ca intern'}
                              </Button>
                            )}
                            {c.status !== 'PENDING' && c.status !== 'PLANNED' && (
                              <>
                                <a href={foiParcursApi.getContractPdfUrl(c.id, 'legal')} target="_blank" rel="noopener">
                                  <Button variant="outline" size="sm">
                                    <FileText className="mr-1.5 h-3.5 w-3.5" />
                                    Legal PDF
                                  </Button>
                                </a>
                                <a href={foiParcursApi.getContractPdfUrl(c.id, 'custom')} target="_blank" rel="noopener">
                                  <Button variant="outline" size="sm">
                                    <FileText className="mr-1.5 h-3.5 w-3.5" />
                                    Custom PDF
                                  </Button>
                                </a>
                              </>
                            )}
                          </div>
                        </TableCell>
                      </TableRow>
                    )}
                  </React.Fragment>
                )
              })}
            </TableBody>
          </Table>
        </Card>
      )}

      {/* Allocation Dialog */}
      {allocatingContract && (
        <AllocateClientDialog
          contractId={allocatingContract.id}
          defaultAdvisor={allocatingContract.advisor_name || user?.name || ''}
          defaultItinerary={allocatingContract.itinerary || ''}
          companyId={allocatingContract.company_id}
          routeType={allocatingContract.route_type as 'TD' | 'Comodat'}
          distanceKm={allocatingContract.distance_km}
          onClose={() => setAllocatingContract(null)}
          onAllocated={() => {
            setAllocatingContract(null)
            queryClient.invalidateQueries({ queryKey: ['foi-contracts-all'] })
          }}
        />
      )}
      {extending && (
        <ExtendSessionDialog
          session={extending}
          submitting={extendMutation.isPending}
          onClose={() => setExtending(null)}
          onSubmit={(returnDatetime) => extendMutation.mutate({ id: extending.id, return_datetime: returnDatetime })}
        />
      )}
      {historySession && (
        <SessionHistoryModal session={historySession} onClose={() => setHistorySession(null)} />
      )}
      {startingInternal && (() => {
        const v = vinVehicle.get(startingInternal.vin)
        return (
          <InternalStartDialog
            session={startingInternal}
            vehicleName={v ? [v.brand || v.mark, v.model].filter(Boolean).join(' ') : undefined}
            defaultKm={v?.mileage_floor ?? v?.odometer_km ?? null}
            submitting={startInternalMutation.isPending}
            onClose={() => setStartingInternal(null)}
            onSubmit={(odometer_start) => startInternalMutation.mutate({ id: startingInternal.id, odometer_start })}
          />
        )
      })()}
      {correcting && (
        <CorrectSessionDialog
          session={correcting}
          submitting={correctMutation.isPending}
          onClose={() => setCorrecting(null)}
          onSubmit={(data) => correctMutation.mutate({ id: correcting.id, data })}
        />
      )}
    </div>
  )
}

// ── Allocate Client Dialog ──
function AllocateClientDialog({
  contractId,
  defaultAdvisor,
  defaultItinerary,
  companyId,
  routeType,
  distanceKm,
  onClose,
  onAllocated,
}: {
  contractId: number
  defaultAdvisor: string
  defaultItinerary: string
  companyId: number
  routeType: 'TD' | 'Comodat'
  distanceKm: number
  onClose: () => void
  onAllocated: () => void
}) {
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedClient, setSelectedClient] = useState<{ id: number; name: string } | null>(null)
  const [itinerary, setItinerary] = useState(defaultItinerary)
  const [advisorName, setAdvisorName] = useState(defaultAdvisor)
  const [error, setError] = useState('')

  const { data: searchResults } = useQuery({
    queryKey: ['fp-clients-search', searchQuery],
    queryFn: () => foiParcursApi.searchClients(searchQuery, 10),
    enabled: searchQuery.length >= 2,
    staleTime: 10_000,
  })

  const allocateMutation = useMutation({
    mutationFn: () =>
      foiParcursApi.allocateClient(contractId, {
        client_id: selectedClient!.id,
        itinerary,
        advisor_name: advisorName,
      }),
    onSuccess: () => onAllocated(),
    onError: (err: any) => {
      setError(err?.data?.error || err?.message || 'Failed to allocate')
    },
  })

  const handleSubmit = () => {
    setError('')
    if (!selectedClient) return setError('Select a client')
    if (!advisorName.trim()) return setError('Advisor name is required')
    allocateMutation.mutate()
  }

  return (
    <Dialog open onOpenChange={onClose}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Allocate Client</DialogTitle>
        </DialogHeader>
        <div className="space-y-4">
          {/* Client search */}
          <div className="space-y-1.5">
            <Label className="text-xs">Client</Label>
            {selectedClient ? (
              <div className="flex items-center gap-2 mt-1">
                <Badge variant="outline" className="py-1.5 px-3">{selectedClient.name}</Badge>
                <Button variant="ghost" size="sm" onClick={() => setSelectedClient(null)}>Change</Button>
              </div>
            ) : (
              <div className="relative mt-1">
                <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                <Input
                  className="pl-9"
                  placeholder="Search by name, phone..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                />
                {searchQuery.length >= 2 && searchResults?.clients && (
                  <div className="absolute z-10 mt-1 w-full rounded-md border bg-popover shadow-md max-h-48 overflow-y-auto">
                    {searchResults.clients.length === 0 ? (
                      <div className="p-3 text-sm text-muted-foreground">No clients found</div>
                    ) : (
                      searchResults.clients.map((c) => (
                        <button
                          key={c.id}
                          className="w-full px-3 py-2 text-left text-sm hover:bg-accent flex justify-between"
                          onClick={() => {
                            setSelectedClient({ id: c.id, name: c.name })
                            setSearchQuery('')
                          }}
                        >
                          <span className="font-medium">{c.name}</span>
                          <span className="text-muted-foreground">{c.phone}</span>
                        </button>
                      ))
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Itinerary with auto-fill */}
          <ItineraryField
            value={itinerary}
            companyId={companyId}
            routeType={routeType}
            distanceKm={distanceKm}
            onChange={(v) => setItinerary(v.slice(0, 500))}
          />

          {/* Advisor */}
          <div className="space-y-1.5">
            <Label className="text-xs">Advisor Name</Label>
            <Input value={advisorName} onChange={(e) => setAdvisorName(e.target.value)} className="mt-1" />
          </div>

          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={handleSubmit} disabled={allocateMutation.isPending}>
            {allocateMutation.isPending ? 'Allocating...' : 'Allocate Client'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// ── Stock Tab (Vehicle CRUD) ──
const STOCK_COLUMNS = [
  { key: 'model', label: 'Model', default: true },
  { key: 'mark', label: 'Mark', default: false },
  { key: 'vin', label: 'VIN', default: true },
  { key: 'car_id', label: 'Car ID', default: true },
  { key: 'reg_number', label: 'Reg. No.', default: true },
  { key: 'brand', label: 'Brand', default: false },
  { key: 'color', label: 'Color', default: false },
  { key: 'fuel_type', label: 'Fuel Type', default: true },
  { key: 'capacity', label: 'Capacity', default: true },
  { key: 'odometer', label: 'Odometer', default: true },
  { key: 'age', label: 'Zile Stoc', default: true },
  { key: 'company', label: 'Company', default: false },
  { key: 'vignette', label: 'Rovinietă', default: false },
  { key: 'itp', label: 'ITP', default: false },
  { key: 'rca', label: 'RCA', default: false },
] as const

type StockColumnKey = (typeof STOCK_COLUMNS)[number]['key']

/** Formats a validity date + a color class: red if expired, amber within 30 days. */
function fmtValidity(dateStr?: string | null): string {
  if (!dateStr) return '—'
  const d = new Date(dateStr)
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString('ro-RO')
}
function validityCls(dateStr?: string | null): string {
  if (!dateStr) return 'text-muted-foreground'
  const d = new Date(dateStr)
  if (Number.isNaN(d.getTime())) return 'text-muted-foreground'
  const days = Math.floor((d.getTime() - Date.now()) / 86_400_000)
  if (days < 0) return 'text-red-600 font-semibold'
  if (days <= 30) return 'text-amber-600 font-semibold'
  return ''
}

// Unified value shape for the vehicle Add/Edit form (shared by the inline Add
// card and the Edit modal so the two never drift apart).
interface VehicleFormValue {
  car_id: string
  vin: string
  registration_number: string
  mark: string
  model: string
  color: string
  fuel_type: string
  fuel_tank_capacity_liters: number
  battery_capacity_kwh: number
  odometer_km: string
  norma_combustibil: string
  norma_energie: string
  category: string
  company_id: string
  document_type: DocType
  // Service (Mașini de curtoazie) per-car price + policy — blank inherits the
  // company default (SettingsTab's "Politică implicită" section). Strings so
  // the inputs can be genuinely empty (⇒ send null, not 0).
  svc_tariff_eur_day: string
  svc_tariff_eur_month: string
  svc_km_included_day: string
  svc_extra_km_eur: string
  svc_deposit_eur: string
  svc_franchise_eur: string
  rental_category_id: string
  vignette_valid_until: string
  itp_valid_until: string
  insurance_valid_until: string
  insurance_doc: string
  talon_doc: string
  civ_doc: string
  registration_doc: string
  offer_doc: string
}

function emptyVehicleForm(companyId?: number, documentType: DocType = 'sales'): VehicleFormValue {
  return {
    car_id: '', vin: '', registration_number: '', mark: '', model: '', color: '',
    fuel_type: 'Diesel', fuel_tank_capacity_liters: 50, battery_capacity_kwh: 0,
    odometer_km: '', norma_combustibil: '', norma_energie: '', category: '', company_id: companyId ? String(companyId) : '',
    document_type: documentType,
    svc_tariff_eur_day: '', svc_tariff_eur_month: '', svc_km_included_day: '',
    svc_extra_km_eur: '', svc_deposit_eur: '', svc_franchise_eur: '',
    rental_category_id: '',
    vignette_valid_until: '', itp_valid_until: '', insurance_valid_until: '',
    insurance_doc: '', talon_doc: '', civ_doc: '', registration_doc: '', offer_doc: '',
  }
}

function vehicleToForm(v: FpVehicle): VehicleFormValue {
  return {
    car_id: v.car_id || '',
    vin: v.vin,
    registration_number: v.registration_number || '',
    mark: v.mark,
    model: v.model,
    color: v.color || '',
    fuel_type: v.fuel_type || 'Diesel',
    fuel_tank_capacity_liters: v.fuel_tank_capacity_liters ?? 0,
    battery_capacity_kwh: v.battery_capacity_kwh ?? 0,
    odometer_km: v.odometer_km != null ? String(v.odometer_km) : '',
    norma_combustibil: v.norma_combustibil != null ? String(v.norma_combustibil) : '',
    norma_energie: v.norma_energie != null ? String(v.norma_energie) : '',
    category: v.category || '',
    company_id: v.company_id ? String(v.company_id) : '',
    document_type: (v.document_type as DocType) ?? 'sales',
    svc_tariff_eur_day: v.svc_tariff_eur_day != null ? String(v.svc_tariff_eur_day) : '',
    svc_tariff_eur_month: v.svc_tariff_eur_month != null ? String(v.svc_tariff_eur_month) : '',
    svc_km_included_day: v.svc_km_included_day != null ? String(v.svc_km_included_day) : '',
    svc_extra_km_eur: v.svc_extra_km_eur != null ? String(v.svc_extra_km_eur) : '',
    svc_deposit_eur: v.svc_deposit_eur != null ? String(v.svc_deposit_eur) : '',
    svc_franchise_eur: v.svc_franchise_eur != null ? String(v.svc_franchise_eur) : '',
    rental_category_id: v.rental_category_id != null ? String(v.rental_category_id) : '',
    vignette_valid_until: v.vignette_valid_until ? String(v.vignette_valid_until).slice(0, 10) : '',
    itp_valid_until: v.itp_valid_until ? String(v.itp_valid_until).slice(0, 10) : '',
    insurance_valid_until: v.insurance_valid_until ? String(v.insurance_valid_until).slice(0, 10) : '',
    insurance_doc: v.insurance_doc || '',
    talon_doc: v.talon_doc || '',
    civ_doc: v.civ_doc || '',
    registration_doc: v.registration_doc || '',
    offer_doc: v.offer_doc || '',
  }
}

function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const r = new FileReader()
    r.onload = () => resolve(String(r.result))
    r.onerror = reject
    r.readAsDataURL(file)
  })
}

/** Downscale big photos before storing as base64 (PDFs are kept as-is). */
function downscaleImage(dataUrl: string, maxDim = 1600, quality = 0.72): Promise<string> {
  return new Promise((resolve) => {
    const img = new Image()
    img.onload = () => {
      let { width, height } = img
      if (Math.max(width, height) > maxDim) {
        const scale = maxDim / Math.max(width, height)
        width = Math.round(width * scale)
        height = Math.round(height * scale)
      }
      const canvas = document.createElement('canvas')
      canvas.width = width
      canvas.height = height
      const ctx = canvas.getContext('2d')
      if (!ctx) return resolve(dataUrl)
      ctx.drawImage(img, 0, 0, width, height)
      resolve(canvas.toDataURL('image/jpeg', quality))
    }
    img.onerror = () => resolve(dataUrl)
    img.src = dataUrl
  })
}

async function fileToDoc(file: File): Promise<string> {
  const dataUrl = await fileToDataUrl(file)
  return file.type.startsWith('image/') ? downscaleImage(dataUrl) : dataUrl
}

/** Open a stored document in a new tab. Browsers block top-level navigation to
 *  `data:` URLs (so a plain <a href="data:..."> does nothing), so convert the
 *  base64 data URL to a Blob and open a `blob:` object URL instead. */
function openDoc(value: string) {
  if (!value) return
  if (!value.startsWith('data:')) {
    window.open(value, '_blank', 'noopener,noreferrer')
    return
  }
  try {
    const [meta, b64] = value.split(',', 2)
    const mime = meta.match(/data:([^;]+)/)?.[1] || 'application/octet-stream'
    const bin = atob(b64)
    const bytes = new Uint8Array(bin.length)
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
    const url = URL.createObjectURL(new Blob([bytes], { type: mime }))
    window.open(url, '_blank', 'noopener,noreferrer')
    setTimeout(() => URL.revokeObjectURL(url), 60000)
  } catch {
    window.open(value, '_blank', 'noopener,noreferrer')
  }
}

/** Upload / preview / clear a single base64 document (image or PDF). */
function DocUpload({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  const isImg = value.startsWith('data:image')
  return (
    <div className="space-y-1.5">
      <Label className="text-xs">{label}</Label>
      {value ? (
        <div className="flex items-center gap-2">
          {isImg ? (
            <img src={value} alt={label} className="h-14 w-14 rounded border object-cover" />
          ) : (
            <div className="flex h-14 w-14 items-center justify-center rounded border bg-muted text-[10px] font-semibold text-muted-foreground">PDF</div>
          )}
          <button type="button" onClick={() => openDoc(value)} className="text-xs text-primary underline">Vezi</button>
          <button type="button" onClick={() => onChange('')} className="text-xs text-destructive">Șterge</button>
        </div>
      ) : (
        <label className="flex h-14 cursor-pointer items-center justify-center rounded border border-dashed text-xs text-muted-foreground hover:bg-muted/40">
          Încarcă (foto/PDF)
          <input
            type="file"
            accept="image/*,application/pdf"
            className="hidden"
            onChange={async (e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (f) onChange(await fileToDoc(f))
            }}
          />
        </label>
      )}
    </div>
  )
}

/** The full vehicle field grid, in the canonical column order. Shared by the
 *  Add card and the Edit modal. Brand is read-only (set from the header on Add,
 *  kept as-is on Edit) — UNLESS the caller passes `onBrandChange` (the Add
 *  card only): then, once the "Parc / Tip document" is switched to Service,
 *  Brand becomes an editable any-brand picker so a courtesy car can belong to
 *  a brand different from whatever the header is currently filtered to. */
export function VehicleFormFields({
  value,
  onChange,
  brandLabel,
  companies,
  brand,
  onBrandChange,
  lockDocType = false,
}: {
  value: VehicleFormValue
  onChange: (patch: Partial<VehicleFormValue>) => void
  brandLabel: string
  companies: { id: number; company: string }[]
  brand?: string
  onBrandChange?: (v: string) => void
  /** Lock the "Parc / Tip document" selector — used when adding a car, where the
   *  pool is dictated by the active gate (Vânzări vs Mașini de curtoazie). */
  lockDocType?: boolean
}) {
  // The company's document types drive the "Parc / Tip document" selector and
  // whether the rental pricing block shows (is_rental).
  const _companyId = Number(value.company_id) || 0
  const { data: docTypesData } = useQuery({
    queryKey: ['fp-document-types', _companyId],
    queryFn: () => foiParcursApi.getDocumentTypes(_companyId),
    enabled: _companyId > 0,
    staleTime: 30_000,
  })
  const docTypes = docTypesData?.types ?? []
  const selectedDocType = docTypes.find((t) => t.key === value.document_type)
  const isRentalType = !!selectedDocType?.is_rental
  const { data: rentalCatsData } = useQuery({
    queryKey: ['fp-rental-categories', _companyId],
    queryFn: () => foiParcursApi.getRentalCategories(_companyId, true),
    enabled: _companyId > 0 && isRentalType,
    staleTime: 30_000,
  })
  const rentalCategories = rentalCatsData?.categories ?? []
  // Non-sales pools are multi-brand (courtesy/rental fleet independent of the
  // dealer franchise), so allow any brand there.
  const allowAnyBrand = value.document_type !== 'sales' && !!onBrandChange
  const { data: allBrandsData } = useQuery({
    queryKey: ['fp-all-brands'],
    queryFn: () => foiParcursApi.getAllBrands(),
    enabled: allowAnyBrand,
    staleTime: 60_000,
  })
  const allBrands = allBrandsData?.brands ?? []
  return (
    <div className="space-y-4">
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
      <div className="space-y-1.5">
        <Label className="text-xs">Model</Label>
        <Input value={value.model} onChange={(e) => onChange({ model: e.target.value })} placeholder="e.g., EX90" required />
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Mark</Label>
        <Input value={value.mark} onChange={(e) => onChange({ mark: e.target.value })} placeholder="e.g., VOLVO" required />
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">VIN</Label>
        <Input value={value.vin} onChange={(e) => onChange({ vin: e.target.value.toUpperCase() })} placeholder="e.g., YV1TFEVB1SG004808" required />
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Car ID</Label>
        <Input value={value.car_id} onChange={(e) => onChange({ car_id: e.target.value })} placeholder="internal ID" />
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Reg. No.</Label>
        <Input
          value={value.registration_number}
          onChange={(e) => onChange({ registration_number: formatRoPlate(e.target.value) })}
          placeholder="ex. CJ 12 ABC / CJ 0231879"
          className={cn(value.registration_number !== '' && !isValidRoPlate(value.registration_number) && 'ring-2 ring-destructive')}
        />
        {value.registration_number !== '' && !isValidRoPlate(value.registration_number) && (
          <p className="text-xs text-destructive">Format placă invalid (ex. CJ 12 ABC / B 123 XYZ / CJ 0231879).</p>
        )}
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Brand</Label>
        {allowAnyBrand ? (
          <Select value={brand || ''} onValueChange={onBrandChange}>
            <SelectTrigger><SelectValue placeholder="Selectează brand..." /></SelectTrigger>
            <SelectContent>
              {allBrands.map((b) => (
                <SelectItem key={b} value={b}>{b}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : (
          <Input value={brandLabel} readOnly disabled />
        )}
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Color</Label>
        <Input value={value.color} onChange={(e) => onChange({ color: e.target.value })} placeholder="e.g., Soul Red" />
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Fuel Type</Label>
        <Select value={value.fuel_type} onValueChange={(v) => onChange({ fuel_type: v })}>
          <SelectTrigger><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="Benzina">Benzina</SelectItem>
            <SelectItem value="Diesel">Diesel</SelectItem>
            <SelectItem value="Electric">Electric</SelectItem>
            <SelectItem value="Hybrid">Hybrid</SelectItem>
            <SelectItem value="Plug-in Hybrid">Plug-in Hybrid</SelectItem>
          </SelectContent>
        </Select>
      </div>
      {usesFuelTank(value.fuel_type) && (
        <div className="space-y-1.5">
          <Label className="text-xs">Fuel capacity (L)</Label>
          <Input type="number" min={0} step="any" value={value.fuel_tank_capacity_liters} onChange={(e) => onChange({ fuel_tank_capacity_liters: Number(e.target.value) })} required />
        </div>
      )}
      {usesBattery(value.fuel_type) && (
        <div className="space-y-1.5">
          <Label className="text-xs">Battery capacity (kWh)</Label>
          <Input type="number" min={0} step="any" value={value.battery_capacity_kwh} onChange={(e) => onChange({ battery_capacity_kwh: Number(e.target.value) })} required />
        </div>
      )}
      <div className="space-y-1.5">
        <Label className="text-xs">Starting odometer (km)</Label>
        <Input type="number" min={0} value={value.odometer_km} onChange={(e) => onChange({ odometer_km: e.target.value })} placeholder="e.g., 12" />
      </div>
      {usesFuelTank(value.fuel_type) && (
        <div className="space-y-1.5">
          <Label className="text-xs">Normă consum (l/100 km)</Label>
          <Input type="number" min={0} step="0.1" value={value.norma_combustibil} onChange={(e) => onChange({ norma_combustibil: e.target.value })} placeholder="ex. 6.5" />
        </div>
      )}
      {usesBattery(value.fuel_type) && (
        <div className="space-y-1.5">
          <Label className="text-xs">Normă energie (kWh/100 km)</Label>
          <Input type="number" min={0} step="0.1" value={value.norma_energie} onChange={(e) => onChange({ norma_energie: e.target.value })} placeholder="ex. 17.5" />
        </div>
      )}
      <div className="space-y-1.5">
        <Label className="text-xs">Categorie</Label>
        <Input value={value.category} onChange={(e) => onChange({ category: e.target.value })} placeholder="ex. AUTOTURISM M1G" />
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Company</Label>
        <Select value={value.company_id} onValueChange={(v) => onChange({ company_id: v })}>
          <SelectTrigger><SelectValue placeholder="Select company..." /></SelectTrigger>
          <SelectContent>
            {companies.map((c) => <SelectItem key={c.id} value={String(c.id)}>{c.company}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      <div className="space-y-1.5">
        <Label className="text-xs">Parc / Tip document</Label>
        <Select value={value.document_type} onValueChange={(v) => onChange({ document_type: v as DocType })} disabled={lockDocType}>
          <SelectTrigger><SelectValue /></SelectTrigger>
          <SelectContent>
            {(docTypes.length
              ? docTypes.map((t) => ({ key: t.key, label: t.label }))
              : [{ key: 'sales', label: DOC_TYPE_LABELS.sales }, { key: 'service', label: DOC_TYPE_LABELS.service }]
            ).concat(
              // keep the current value selectable even if it's inactive/missing
              value.document_type && !docTypes.some((t) => t.key === value.document_type)
                ? [{ key: value.document_type, label: DOC_TYPE_LABELS[value.document_type] || value.document_type }]
                : [],
            ).map((o) => <SelectItem key={o.key} value={o.key}>{o.label}</SelectItem>)}
          </SelectContent>
        </Select>
        {lockDocType && (
          <p className="text-[11px] text-muted-foreground">
            Determinat de parcul curent ({selectedDocType?.label || DOC_TYPE_LABELS[value.document_type] || value.document_type}).
          </p>
        )}
      </div>
    </div>

    {isRentalType && (
      <div className="space-y-3 border-t pt-4">
        <div className="space-y-1.5">
          <Label className="text-xs">Categorie tarifară</Label>
          <Select
            value={value.rental_category_id || 'none'}
            onValueChange={(v) => onChange({ rental_category_id: v === 'none' ? '' : v })}
          >
            <SelectTrigger><SelectValue placeholder="Fără categorie" /></SelectTrigger>
            <SelectContent>
              <SelectItem value="none">Fără categorie (tarif per mașină)</SelectItem>
              {rentalCategories.map((c) => (
                <SelectItem key={c.id} value={String(c.id)}>{c.name}</SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">
            Prețul se ia din categoria selectată (Settings → Tarife închiriere). Câmpurile de mai jos se folosesc doar când nu e selectată o categorie.
          </p>
        </div>
        <p className="text-sm font-semibold">Preț & politică (Mașini de curtoazie)</p>
        <p className="text-xs text-muted-foreground">
          Câmp gol = moștenește politica implicită a companiei (Settings → Politică implicită mașini de curtoazie).
        </p>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div className="space-y-1.5">
            <Label className="text-xs">Tarif €/zi</Label>
            <Input type="number" min={0} step="0.01" value={value.svc_tariff_eur_day} onChange={(e) => onChange({ svc_tariff_eur_day: e.target.value })} placeholder="implicit companie" />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">Tarif €/lună</Label>
            <Input type="number" min={0} step="0.01" value={value.svc_tariff_eur_month} onChange={(e) => onChange({ svc_tariff_eur_month: e.target.value })} placeholder="implicit companie" />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">Km incluși/zi</Label>
            <Input type="number" min={0} value={value.svc_km_included_day} onChange={(e) => onChange({ svc_km_included_day: e.target.value })} placeholder="implicit companie" />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">Extra km (€)</Label>
            <Input type="number" min={0} step="0.01" value={value.svc_extra_km_eur} onChange={(e) => onChange({ svc_extra_km_eur: e.target.value })} placeholder="implicit companie" />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">Garanție (€)</Label>
            <Input type="number" min={0} step="0.01" value={value.svc_deposit_eur} onChange={(e) => onChange({ svc_deposit_eur: e.target.value })} placeholder="implicit companie" />
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">Franșiză (€)</Label>
            <Input type="number" min={0} step="0.01" value={value.svc_franchise_eur} onChange={(e) => onChange({ svc_franchise_eur: e.target.value })} placeholder="implicit companie" />
          </div>
        </div>
      </div>
    )}

    <div className="space-y-3 border-t pt-4">
      <p className="text-sm font-semibold">Documente & Valabilități</p>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <div className="space-y-1.5">
          <Label className="text-xs">Rovinietă valabilă până la</Label>
          <Input type="date" value={value.vignette_valid_until} onChange={(e) => onChange({ vignette_valid_until: e.target.value })} />
        </div>
        <div className="space-y-1.5">
          <Label className="text-xs">ITP valabil până la</Label>
          <Input type="date" value={value.itp_valid_until} onChange={(e) => onChange({ itp_valid_until: e.target.value })} />
        </div>
        <div className="space-y-1.5">
          <Label className="text-xs">RCA valabil până la</Label>
          <Input type="date" value={value.insurance_valid_until} onChange={(e) => onChange({ insurance_valid_until: e.target.value })} />
        </div>
        <DocUpload label="Asigurare (RCA)" value={value.insurance_doc} onChange={(v) => onChange({ insurance_doc: v })} />
        <DocUpload label="Talon" value={value.talon_doc} onChange={(v) => onChange({ talon_doc: v })} />
        <DocUpload label="Carte de identitate (CIV)" value={value.civ_doc} onChange={(v) => onChange({ civ_doc: v })} />
        <DocUpload label="Documente înmatriculare" value={value.registration_doc} onChange={(v) => onChange({ registration_doc: v })} />
      <DocUpload label="Ofertă (trimisă pe email după test drive)" value={value.offer_doc} onChange={(v) => onChange({ offer_doc: v })} />
      </div>
    </div>
    </div>
  )
}

function StockTab({ companyId, brand, toolbarSlot, documentType = 'sales' }: { companyId: number; brand: string; toolbarSlot?: HTMLElement | null; documentType?: DocType }) {
  const queryClient = useQueryClient()
  const [showAdd, setShowAdd] = useState(false)
  const [expandedVehicleId, setExpandedVehicleId] = useState<number | string | null>(null)
  const [editVehicle, setEditVehicle] = useState<FpVehicle | null>(null)
  const [editForm, setEditForm] = useState<VehicleFormValue>(emptyVehicleForm())
  const [editError, setEditError] = useState('')
  // Persisted per-user column preference — the chosen view survives reloads (the
  // user's default). Stored as an array of keys; derived into a Set for lookups.
  const [visibleColKeys, setVisibleColKeys] = usePersistentState<StockColumnKey[]>(
    'fp.stockCols',
    STOCK_COLUMNS.filter((c) => c.default).map((c) => c.key),
  )
  const visibleCols = React.useMemo(() => new Set(visibleColKeys), [visibleColKeys])
  const [showColMenu, setShowColMenu] = useState(false)
  const [showArchived, setShowArchived] = useState(false)
  const isMobile = useIsMobile()
  // Column sort — Odometer / Fuel Type / Zile Stoc. Header click cycles asc → desc → none.
  const [sort, setSort] = useState<{ key: 'odometer' | 'fuel_type' | 'age' | null; dir: 'asc' | 'desc' }>({
    key: null,
    dir: 'asc',
  })
  const toggleSort = (key: 'odometer' | 'fuel_type' | 'age') =>
    setSort((s) => (s.key === key ? (s.dir === 'asc' ? { key, dir: 'desc' } : { key: null, dir: 'asc' }) : { key, dir: 'asc' }))
  // Fuel-type column filter (empty = show all).
  const [fuelFilter, setFuelFilter] = useState<Set<string>>(new Set())
  const toggleFuel = (ft: string) =>
    setFuelFilter((prev) => {
      const next = new Set(prev)
      if (next.has(ft)) next.delete(ft)
      else next.add(ft)
      return next
    })
  const [newVehicle, setNewVehicle] = useState<VehicleFormValue>(() => emptyVehicleForm(companyId, documentType))
  const [error, setError] = useState('')
  // The "Parc / Tip document" of a new car is dictated by the active gate
  // (Vânzări vs Mașini de curtoazie) and locked — you add cars into the park
  // you're viewing. Keep it in sync if the gate switches while the form is open.
  useEffect(() => {
    setNewVehicle((v) => (v.document_type === documentType ? v : { ...v, document_type: documentType }))
  }, [documentType])
  // Brand of the vehicle being added — defaults to (and follows) the header's
  // selected brand while the Add form's own "Parc / Tip document" stays on
  // Sales, but becomes independently selectable (any active brand) once it's
  // switched to Service, so a courtesy car can belong to a different brand
  // than the dealer currently in view (e.g. a VW loaner on an Audi dealer).
  const [newVehicleBrand, setNewVehicleBrand] = useState(brand)
  useEffect(() => {
    if (newVehicle.document_type === 'sales') setNewVehicleBrand(brand)
  }, [brand, newVehicle.document_type])

  const { data: vehiclesData, isLoading } = useQuery({
    queryKey: ['fp-vehicles', companyId, showArchived, documentType],
    // active_only=false returns archived vehicles too (marked is_active=false).
    queryFn: () => foiParcursApi.getVehicles(!showArchived, documentType),
    staleTime: 30_000,
  })

  // Filter vehicles by selected company and brand, then by the Fuel Type column filter.
  const baseVehicles = vehiclesData?.vehicles?.filter(
    (v) => (!companyId || v.company_id === companyId) && (!brand || v.brand === brand)
  ) ?? []
  const fuelOptions = [...new Set(baseVehicles.map((v) => v.fuel_type).filter(Boolean))].sort() as string[]
  const filteredVehicles =
    fuelFilter.size === 0 ? baseVehicles : baseVehicles.filter((v) => fuelFilter.has(v.fuel_type))

  // Sort a copy; numeric nulls always sort last regardless of direction.
  const sortedVehicles = React.useMemo(() => {
    if (!sort.key) return filteredVehicles
    const numKey = (v: FpVehicle): number | null =>
      sort.key === 'odometer'
        ? v.odometer_km ?? v.mileage_floor ?? null
        : sort.key === 'age'
          ? v.created_at
            ? Math.floor((Date.now() - new Date(v.created_at).getTime()) / 86_400_000)
            : null
          : null
    const arr = [...filteredVehicles]
    arr.sort((a, b) => {
      if (sort.key === 'fuel_type') {
        const cmp = (a.fuel_type || '').localeCompare(b.fuel_type || '', 'ro')
        return sort.dir === 'asc' ? cmp : -cmp
      }
      const ka = numKey(a)
      const kb = numKey(b)
      if (ka == null && kb == null) return 0
      if (ka == null) return 1
      if (kb == null) return -1
      return sort.dir === 'asc' ? ka - kb : kb - ka
    })
    return arr
  }, [filteredVehicles, sort])

  // Sort affordance shown in a clickable column header.
  const sortIcon = (key: 'odometer' | 'fuel_type' | 'age') =>
    sort.key === key ? (sort.dir === 'asc' ? '▲' : '▼') : '⇅'
  const sortIconCls = (key: 'odometer' | 'fuel_type' | 'age') =>
    sort.key === key ? 'text-primary' : 'text-muted-foreground/50'

  const { data: companiesData } = useQuery({
    queryKey: ['fp-companies'],
    queryFn: () => foiParcursApi.getCompanies(),
    staleTime: 60_000,
  })

  const createMutation = useMutation({
    mutationFn: () =>
      foiParcursApi.createVehicle({
        vin: newVehicle.vin.toUpperCase().trim(),
        registration_number: newVehicle.registration_number.trim() || undefined,
        car_id: newVehicle.car_id.trim() || undefined,
        mark: newVehicle.mark.trim(),
        brand: newVehicleBrand || undefined,
        model: newVehicle.model.trim(),
        color: newVehicle.color.trim() || undefined,
        fuel_type: newVehicle.fuel_type,
        fuel_tank_capacity_liters: usesFuelTank(newVehicle.fuel_type) ? newVehicle.fuel_tank_capacity_liters : null,
        battery_capacity_kwh: usesBattery(newVehicle.fuel_type) ? newVehicle.battery_capacity_kwh : null,
        odometer_km: newVehicle.odometer_km.trim() === '' ? null : Number(newVehicle.odometer_km),
        norma_combustibil: newVehicle.norma_combustibil.trim() === '' ? null : Number(newVehicle.norma_combustibil),
        norma_energie: newVehicle.norma_energie.trim() === '' ? null : Number(newVehicle.norma_energie),
        category: newVehicle.category.trim() || null,
        company_id: newVehicle.company_id ? Number(newVehicle.company_id) : undefined,
        document_type: newVehicle.document_type,
        svc_tariff_eur_day: newVehicle.svc_tariff_eur_day.trim() === '' ? null : Number(newVehicle.svc_tariff_eur_day),
        svc_tariff_eur_month: newVehicle.svc_tariff_eur_month.trim() === '' ? null : Number(newVehicle.svc_tariff_eur_month),
        svc_km_included_day: newVehicle.svc_km_included_day.trim() === '' ? null : Number(newVehicle.svc_km_included_day),
        svc_extra_km_eur: newVehicle.svc_extra_km_eur.trim() === '' ? null : Number(newVehicle.svc_extra_km_eur),
        svc_deposit_eur: newVehicle.svc_deposit_eur.trim() === '' ? null : Number(newVehicle.svc_deposit_eur),
        svc_franchise_eur: newVehicle.svc_franchise_eur.trim() === '' ? null : Number(newVehicle.svc_franchise_eur),
        rental_category_id: newVehicle.rental_category_id.trim() === '' ? null : Number(newVehicle.rental_category_id),
        vignette_valid_until: newVehicle.vignette_valid_until || undefined,
        itp_valid_until: newVehicle.itp_valid_until || undefined,
        insurance_valid_until: newVehicle.insurance_valid_until || undefined,
        insurance_doc: newVehicle.insurance_doc || undefined,
        talon_doc: newVehicle.talon_doc || undefined,
        civ_doc: newVehicle.civ_doc || undefined,
        registration_doc: newVehicle.registration_doc || undefined,
        offer_doc: newVehicle.offer_doc || undefined,
      }),
    onSuccess: () => {
      setError('')
      setShowAdd(false)
      setNewVehicle(emptyVehicleForm(companyId, documentType))
      setNewVehicleBrand(brand)
      queryClient.invalidateQueries({ queryKey: ['fp-vehicles'] })
    },
    onError: (err: any) => {
      setError(err?.data?.error || err?.message || 'Failed to create vehicle')
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: number; data: Record<string, unknown> }) =>
      foiParcursApi.updateVehicle(id, data),
    onSuccess: () => {
      setEditVehicle(null)
      setEditError('')
      queryClient.invalidateQueries({ queryKey: ['fp-vehicles'] })
    },
    onError: (err: any) => {
      setEditError(err?.data?.error || err?.message || 'Failed to update vehicle')
    },
  })

  // Archive a vehicle WITH a reason (Motive arhivare picker in the dialog).
  const [archivingVehicle, setArchivingVehicle] = useState<FpVehicle | null>(null)
  const archiveMutation = useMutation({
    mutationFn: (p: { id: number; category: string; note?: string }) =>
      foiParcursApi.archiveVehicle(p.id, { category: p.category, note: p.note }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['fp-vehicles'] })
      setArchivingVehicle(null)
    },
  })

  // Restore an archived vehicle (is_active back to true).
  const restoreMutation = useMutation({
    mutationFn: (id: number) => foiParcursApi.updateVehicle(id, { is_active: true }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['fp-vehicles'] })
    },
  })

  // Lockout — block/unblock a car from the driving park.
  const [lockingVehicle, setLockingVehicle] = useState<FpVehicle | null>(null)
  const lockMutation = useMutation({
    mutationFn: (p: { id: number; category: string; note?: string; until?: string | null }) =>
      foiParcursApi.lockVehicle(p.id, { category: p.category, note: p.note, until: p.until }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['fp-vehicles'] }); setLockingVehicle(null) },
  })
  const unlockMutation = useMutation({
    mutationFn: (id: number) => foiParcursApi.unlockVehicle(id),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['fp-vehicles'] }); setLockingVehicle(null) },
  })

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    if (!newVehicle.vin.trim()) return setError('VIN is required')
    if (!newVehicle.mark.trim()) return setError('Mark is required')
    if (!newVehicle.model.trim()) return setError('Model is required')
    if (newVehicle.registration_number && !isValidRoPlate(newVehicle.registration_number)) return setError('Numărul de înmatriculare are un format invalid.')
    if (usesFuelTank(newVehicle.fuel_type) && newVehicle.fuel_tank_capacity_liters <= 0) return setError('Fuel capacity (L) must be positive')
    if (usesBattery(newVehicle.fuel_type) && newVehicle.battery_capacity_kwh <= 0) return setError('Battery capacity (kWh) must be positive')
    createMutation.mutate()
  }

  const startEdit = (v: FpVehicle) => {
    setEditError('')
    setEditVehicle(v)
    // The list row is lean (no document blobs), so seed the form from it, then
    // fetch the full vehicle to populate the docs. Without this fetch, saving
    // would send empty docs and wipe the stored files.
    setEditForm(vehicleToForm(v))
    foiParcursApi.getVehicle(v.id)
      .then((res) => {
        const full = res?.vehicle
        if (!full) return
        setEditForm((prev) =>
          prev.vin === v.vin
            ? {
                ...prev,
                insurance_doc: full.insurance_doc || '',
                talon_doc: full.talon_doc || '',
                civ_doc: full.civ_doc || '',
                registration_doc: full.registration_doc || '',
                offer_doc: full.offer_doc || '',
              }
            : prev,
        )
      })
      .catch(() => {/* keep the lean form; docs just won't preload */})
  }

  const saveEdit = () => {
    if (!editVehicle) return
    setEditError('')
    if (!editForm.vin.trim()) return setEditError('VIN is required')
    if (!editForm.mark.trim()) return setEditError('Mark is required')
    if (!editForm.model.trim()) return setEditError('Model is required')
    if (editForm.registration_number && !isValidRoPlate(editForm.registration_number)) return setEditError('Numărul de înmatriculare are un format invalid.')
    const ft = editForm.fuel_type
    if (usesFuelTank(ft) && editForm.fuel_tank_capacity_liters <= 0) return setEditError('Fuel capacity (L) must be positive')
    if (usesBattery(ft) && editForm.battery_capacity_kwh <= 0) return setEditError('Battery capacity (kWh) must be positive')
    updateMutation.mutate({
      id: editVehicle.id,
      data: {
        vin: editForm.vin.toUpperCase().trim(),
        registration_number: editForm.registration_number.trim() || null,
        car_id: editForm.car_id.trim() || null,
        mark: editForm.mark.trim(),
        model: editForm.model.trim(),
        color: editForm.color.trim() || null,
        fuel_type: ft,
        fuel_tank_capacity_liters: usesFuelTank(ft) ? Number(editForm.fuel_tank_capacity_liters) : null,
        battery_capacity_kwh: usesBattery(ft) ? Number(editForm.battery_capacity_kwh) : null,
        odometer_km: editForm.odometer_km.trim() === '' ? null : Number(editForm.odometer_km),
        norma_combustibil: editForm.norma_combustibil.trim() === '' ? null : Number(editForm.norma_combustibil),
        norma_energie: editForm.norma_energie.trim() === '' ? null : Number(editForm.norma_energie),
        category: editForm.category.trim() || null,
        company_id: editForm.company_id ? Number(editForm.company_id) : null,
        document_type: editForm.document_type,
        svc_tariff_eur_day: editForm.svc_tariff_eur_day.trim() === '' ? null : Number(editForm.svc_tariff_eur_day),
        svc_tariff_eur_month: editForm.svc_tariff_eur_month.trim() === '' ? null : Number(editForm.svc_tariff_eur_month),
        svc_km_included_day: editForm.svc_km_included_day.trim() === '' ? null : Number(editForm.svc_km_included_day),
        svc_extra_km_eur: editForm.svc_extra_km_eur.trim() === '' ? null : Number(editForm.svc_extra_km_eur),
        svc_deposit_eur: editForm.svc_deposit_eur.trim() === '' ? null : Number(editForm.svc_deposit_eur),
        svc_franchise_eur: editForm.svc_franchise_eur.trim() === '' ? null : Number(editForm.svc_franchise_eur),
        rental_category_id: editForm.rental_category_id.trim() === '' ? null : Number(editForm.rental_category_id),
        vignette_valid_until: editForm.vignette_valid_until || null,
        itp_valid_until: editForm.itp_valid_until || null,
        insurance_valid_until: editForm.insurance_valid_until || null,
        insurance_doc: editForm.insurance_doc || null,
        talon_doc: editForm.talon_doc || null,
        civ_doc: editForm.civ_doc || null,
        registration_doc: editForm.registration_doc || null,
        offer_doc: editForm.offer_doc || null,
      },
    })
  }

  const toggleCol = (key: StockColumnKey) => {
    // Keep persisted order aligned to STOCK_COLUMNS so the header/cell order is stable.
    setVisibleColKeys((prev) =>
      prev.includes(key)
        ? prev.filter((k) => k !== key)
        : STOCK_COLUMNS.map((c) => c.key).filter((k) => k === key || prev.includes(k)),
    )
  }
  const resetCols = () => setVisibleColKeys(STOCK_COLUMNS.filter((c) => c.default).map((c) => c.key))

  // Mobile forces a compact, fixed column set (no column management there).
  const show = (key: StockColumnKey) =>
    isMobile ? key === 'model' || key === 'vin' || key === 'odometer' : visibleCols.has(key)

  const toolbar = (
    <div className="flex items-center gap-2">
          <label className="flex cursor-pointer items-center gap-1.5 text-xs text-muted-foreground">
            <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} className="rounded" />
            Arată arhivate
          </label>
          <div className="relative hidden md:block">
            <Button size="sm" variant="outline" className="h-8" onClick={() => setShowColMenu(!showColMenu)}>
              <SlidersHorizontal className="mr-1.5 h-4 w-4" />
              Columns
            </Button>
            {showColMenu && (
              <div className="absolute right-0 z-10 mt-1 w-48 rounded-md border bg-popover p-2 shadow-md">
                <p className="px-1 pb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Coloane vizibile</p>
                {STOCK_COLUMNS.map((c) => (
                  <label key={c.key} className="flex items-center gap-2 py-1 text-sm cursor-pointer">
                    <input
                      type="checkbox"
                      checked={visibleCols.has(c.key)}
                      onChange={() => toggleCol(c.key)}
                      className="rounded"
                    />
                    {c.label}
                  </label>
                ))}
                <div className="mt-1 border-t pt-1">
                  <button
                    type="button"
                    className="w-full rounded px-1 py-1 text-left text-xs text-muted-foreground hover:bg-accent"
                    onClick={resetCols}
                  >
                    Resetează la implicit
                  </button>
                </div>
              </div>
            )}
          </div>
          <Button size="sm" className="h-8" onClick={() => setShowAdd(!showAdd)}>
            <Plus className="mr-1.5 h-4 w-4" />
            Add Vehicle
          </Button>
    </div>
  )

  return (
    <div className="space-y-4">
      {toolbarSlot ? createPortal(toolbar, toolbarSlot) : <div className="flex justify-end">{toolbar}</div>}

      {/* Inline Add Form */}
      {showAdd && (
        <Card className="p-4">
          <form onSubmit={handleCreate} className="space-y-4">
            <VehicleFormFields
              value={newVehicle}
              onChange={(patch) => setNewVehicle((p) => ({ ...p, ...patch }))}
              brandLabel={newVehicleBrand || '—'}
              companies={companiesData?.companies ?? []}
              brand={newVehicleBrand}
              onBrandChange={setNewVehicleBrand}
              lockDocType
            />
            {error && <p className="text-sm text-destructive">{error}</p>}
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={createMutation.isPending}>
                {createMutation.isPending ? 'Adding...' : 'Add Vehicle'}
              </Button>
              <Button type="button" variant="outline" size="sm" onClick={() => { setShowAdd(false); setError('') }}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Vehicles Table */}
      {isLoading ? (
        <TableSkeleton rows={4} columns={7} />
      ) : !filteredVehicles.length ? (
        <EmptyState
          icon={<Car className="h-10 w-10" />}
          title="No vehicles in stock"
          description="Add your first vehicle using the button above."
        />
      ) : (
        <Card className="overflow-hidden py-0">
          <Table>
            <TableHeader>
              <TableRow>
                {show('model') && <TableHead>Model</TableHead>}
                {show('mark') && <TableHead>Mark</TableHead>}
                {show('vin') && <TableHead>VIN</TableHead>}
                {show('car_id') && <TableHead>Car ID</TableHead>}
                {show('reg_number') && <TableHead>Reg. No.</TableHead>}
                {show('brand') && <TableHead>Brand</TableHead>}
                {show('color') && <TableHead>Color</TableHead>}
                {show('fuel_type') && (
                  <TableHead className="select-none">
                    <span className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        className="inline-flex items-center gap-1 hover:text-foreground"
                        title="Sortează după combustibil"
                        onClick={() => toggleSort('fuel_type')}
                      >
                        Fuel Type
                        <span aria-hidden className={sortIconCls('fuel_type')}>{sortIcon('fuel_type')}</span>
                      </button>
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <button
                            type="button"
                            title="Filtrează după combustibil"
                            className={cn('rounded p-0.5 hover:bg-accent', fuelFilter.size > 0 ? 'text-primary' : 'text-muted-foreground/60')}
                          >
                            <Filter className="h-3.5 w-3.5" />
                          </button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="start" className="w-44">
                          <DropdownMenuLabel>Combustibil</DropdownMenuLabel>
                          <DropdownMenuSeparator />
                          {fuelOptions.length === 0 && <DropdownMenuItem disabled>Niciun tip</DropdownMenuItem>}
                          {fuelOptions.map((ft) => (
                            <DropdownMenuCheckboxItem
                              key={ft}
                              checked={fuelFilter.has(ft)}
                              onCheckedChange={() => toggleFuel(ft)}
                              onSelect={(e) => e.preventDefault()}
                            >
                              {ft}
                            </DropdownMenuCheckboxItem>
                          ))}
                          {fuelFilter.size > 0 && (
                            <>
                              <DropdownMenuSeparator />
                              <DropdownMenuItem onClick={() => setFuelFilter(new Set())}>Arată toate</DropdownMenuItem>
                            </>
                          )}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </span>
                  </TableHead>
                )}
                {show('capacity') && <TableHead>Capacity</TableHead>}
                {show('odometer') && (
                  <TableHead className="cursor-pointer select-none" title="Sortează după kilometraj" onClick={() => toggleSort('odometer')}>
                    <span className="inline-flex items-center gap-1 hover:text-foreground">
                      Odometer
                      <span aria-hidden className={sortIconCls('odometer')}>{sortIcon('odometer')}</span>
                    </span>
                  </TableHead>
                )}
                {show('age') && (
                  <TableHead className="cursor-pointer select-none" title="Sortează după zile în stoc" onClick={() => toggleSort('age')}>
                    <span className="inline-flex items-center gap-1 hover:text-foreground">
                      Zile Stoc
                      <span aria-hidden className={sortIconCls('age')}>{sortIcon('age')}</span>
                    </span>
                  </TableHead>
                )}
                {show('company') && <TableHead>Company</TableHead>}
                {show('vignette') && <TableHead>Rovinietă</TableHead>}
                {show('itp') && <TableHead>ITP</TableHead>}
                {show('rca') && <TableHead>RCA</TableHead>}
                <TableHead className="w-[100px]">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {sortedVehicles.map((v) => {
                const health = vehicleHealth(v, new Date(), { flagMissingDocs: true })
                const rowGravityCls: Record<Gravity, string> = {
                  critical: 'border-l-4 border-l-red-500 bg-red-50/70 hover:bg-red-100/70 dark:bg-red-950/20 dark:hover:bg-red-950/30',
                  warning: 'border-l-4 border-l-amber-500 bg-amber-50/70 hover:bg-amber-100/70 dark:bg-amber-950/20 dark:hover:bg-amber-950/30',
                  info: 'border-l-4 border-l-slate-300 bg-slate-50/70 hover:bg-slate-100/70 dark:bg-slate-900/20 dark:hover:bg-slate-900/30',
                  ok: 'border-l-4 border-l-emerald-500 bg-emerald-50/50 hover:bg-emerald-100/60 dark:bg-emerald-950/15 dark:hover:bg-emerald-950/25',
                }
                const healthChipCls: Record<HealthTag['gravity'], string> = {
                  critical: 'bg-red-50 text-red-600 dark:bg-red-950/25 dark:text-red-400',
                  warning: 'bg-amber-50 text-amber-600 dark:bg-amber-950/25 dark:text-amber-400',
                  info: 'bg-slate-50 text-slate-500 dark:bg-slate-900/25 dark:text-slate-400',
                }
                const plateFormatted = v.registration_number ? formatRoPlate(v.registration_number) : ''
                const plateNonConform = !!v.registration_number && !isValidRoPlate(plateFormatted)
                return (
                <React.Fragment key={v.id}>
                <TableRow
                  className={cn('cursor-pointer', !v.is_active && 'opacity-60', rowGravityCls[health.gravity])}
                  onClick={() => setExpandedVehicleId((prev) => (prev === v.id ? null : v.id))}
                >
                  {show('model') && (
                    <TableCell>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span>{v.model}</span>
                        {!v.is_active && (
                          <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground">Arhivat</span>
                        )}
                        {v.is_active && (v.locked_out || v.blocked_now) && (
                          <span
                            className="rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold text-red-700 dark:bg-red-950/40 dark:text-red-300"
                            title={v.lockout_note || undefined}
                          >
                            🔒 {(v.locked_out ? v.lockout_category : v.active_block_category) || 'Blocat'}
                            {v.blocked_now && !v.locked_out && v.active_block_end ? ` · până ${fmtValidity(v.active_block_end)}` : ''}
                          </span>
                        )}
                        {v.is_active && !v.locked_out && !v.blocked_now && v.next_block_start && (
                          <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-700 dark:bg-amber-950/40 dark:text-amber-300">
                            🗓 Programat {fmtValidity(v.next_block_start)}
                          </span>
                        )}
                      </div>
                      {((!isMobile && health.tags.length > 0) || !!v.upcoming_planned?.length) && (
                        <div className="mt-1 flex flex-wrap items-center gap-1">
                          {!isMobile && health.tags.slice(0, 3).map((t, i) => (
                            <span
                              key={i}
                              className={cn('rounded px-1 py-px text-[10px] font-medium leading-tight', healthChipCls[t.gravity])}
                            >
                              {t.label}
                            </span>
                          ))}
                          {!isMobile && health.tags.length > 3 && (
                            <span
                              className="rounded px-1 py-px text-[10px] font-medium leading-tight text-muted-foreground"
                              title={health.tags.map((t) => t.label).join(', ')}
                            >
                              +{health.tags.length - 3}
                            </span>
                          )}
                          {!!v.upcoming_planned?.length && (
                            <span className="inline-flex flex-wrap items-center gap-1 align-middle">
                              <span aria-hidden title="Sesiuni planificate" className="text-[10px] text-muted-foreground">🗓</span>
                              {v.upcoming_planned.map((p, i) => {
                                const d = naiveDate(p.departure)
                                const short = d ? d.toLocaleDateString('ro-RO', { day: '2-digit', month: 'short' }) : '—'
                                const full = d
                                  ? d.toLocaleString('ro-RO', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
                                  : '—'
                                return (
                                  <span
                                    key={i}
                                    className="rounded bg-indigo-50 px-1 py-px text-[10px] font-medium leading-tight text-indigo-600 dark:bg-indigo-950/25 dark:text-indigo-400"
                                    title={`${full} — ${p.client || 'Fără client'}`}
                                  >
                                    {short}
                                  </span>
                                )
                              })}
                            </span>
                          )}
                        </div>
                      )}
                    </TableCell>
                  )}
                  {show('mark') && <TableCell>{v.mark}</TableCell>}
                  {show('vin') && <TableCell className="font-mono text-xs">{isMobile ? v.vin.slice(-6) : v.vin}</TableCell>}
                  {show('car_id') && <TableCell className="text-sm">{v.car_id || '—'}</TableCell>}
                  {show('reg_number') && (
                    <TableCell className="text-sm">
                      {v.registration_number ? (
                        <span className="inline-flex items-center gap-1">
                          {plateFormatted}
                          {plateNonConform && (
                            <span
                              className="inline-block h-1.5 w-1.5 rounded-full bg-amber-500"
                              title="Format neconform"
                            />
                          )}
                        </span>
                      ) : (
                        '—'
                      )}
                    </TableCell>
                  )}
                  {show('brand') && <TableCell className="text-sm">{v.brand || '—'}</TableCell>}
                  {show('color') && <TableCell className="text-sm">{v.color || '—'}</TableCell>}
                  {show('fuel_type') && (
                    <TableCell><Badge variant="outline">{v.fuel_type}</Badge></TableCell>
                  )}
                  {show('capacity') && (
                    <TableCell className="text-sm whitespace-nowrap">
                      {[
                        usesFuelTank(v.fuel_type) && v.fuel_tank_capacity_liters ? `${v.fuel_tank_capacity_liters} L` : null,
                        usesBattery(v.fuel_type) && v.battery_capacity_kwh ? `${v.battery_capacity_kwh} kWh` : null,
                      ].filter(Boolean).join(' + ') || '—'}
                    </TableCell>
                  )}
                  {show('odometer') && (
                    <TableCell className="text-sm whitespace-nowrap">
                      {v.odometer_km != null ? `${v.odometer_km.toLocaleString('ro-RO')} km` : '—'}
                    </TableCell>
                  )}
                  {show('age') && (
                    <TableCell className="text-sm whitespace-nowrap text-muted-foreground">
                      {v.created_at
                        ? `${Math.max(0, Math.floor((Date.now() - new Date(v.created_at).getTime()) / 86_400_000))} zile`
                        : '—'}
                    </TableCell>
                  )}
                  {show('company') && (
                    <TableCell className="text-sm text-muted-foreground">{v.company_name || '—'}</TableCell>
                  )}
                  {show('vignette') && (
                    <TableCell className={`whitespace-nowrap text-sm ${validityCls(v.vignette_valid_until)}`}>{fmtValidity(v.vignette_valid_until)}</TableCell>
                  )}
                  {show('itp') && (
                    <TableCell className={`whitespace-nowrap text-sm ${validityCls(v.itp_valid_until)}`}>{fmtValidity(v.itp_valid_until)}</TableCell>
                  )}
                  {show('rca') && (
                    <TableCell className={`whitespace-nowrap text-sm ${validityCls(v.insurance_valid_until)}`}>{fmtValidity(v.insurance_valid_until)}</TableCell>
                  )}
                  <TableCell onClick={(e) => e.stopPropagation()}>
                    <div className="flex gap-1">
                      {v.is_active ? (
                        <>
                          <Button variant="ghost" size="sm" onClick={() => startEdit(v)}>
                            <Pencil className="h-4 w-4" />
                          </Button>
                          <Button variant="ghost" size="sm" title="Blocare parc auto (imediată / programată)"
                            onClick={() => setLockingVehicle(v)}>
                            <Lock className={`h-4 w-4 ${(v.locked_out || v.blocked_now) ? 'text-red-600 dark:text-red-400' : ''}`} />
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-destructive hover:text-destructive"
                            title="Arhivează vehiculul"
                            onClick={() => setArchivingVehicle(v)}
                            disabled={archiveMutation.isPending}
                          >
                            <Archive className="h-4 w-4" />
                          </Button>
                        </>
                      ) : (
                        <Button
                          variant="ghost"
                          size="sm"
                          className="text-xs"
                          title="Restaurează vehiculul"
                          onClick={() => restoreMutation.mutate(v.id)}
                          disabled={restoreMutation.isPending}
                        >
                          <RotateCcw className="mr-1 h-4 w-4" />
                          Restaurează
                        </Button>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
                {expandedVehicleId === v.id && v.vin && (
                  <TableRow className="bg-muted/30 border-l-4 border-l-primary/30 hover:bg-muted/30">
                    <TableCell colSpan={12} className="p-0">
                      <VehicleOdometerHistory vin={v.vin} />
                      <div className="border-t border-border px-4 py-3">
                        <VehicleLockHistory vehicleId={v.id} />
                      </div>
                    </TableCell>
                  </TableRow>
                )}
                </React.Fragment>
                )
              })}
            </TableBody>
          </Table>
        </Card>
      )}

      {/* Edit Vehicle Modal — needs the sm: max-width override or shadcn's
          default sm:max-w-lg (512px) wins on desktop and the form is cramped. */}
      <Dialog open={!!editVehicle} onOpenChange={(open) => { if (!open) { setEditVehicle(null); setEditError('') } }}>
        <DialogContent className="w-[95vw] max-w-[1080px] sm:max-w-[1080px] max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Edit Vehicle</DialogTitle>
          </DialogHeader>
          <VehicleFormFields
            value={editForm}
            onChange={(patch) => setEditForm((p) => ({ ...p, ...patch }))}
            brandLabel={editVehicle?.brand || '—'}
            companies={companiesData?.companies ?? []}
          />
          {editError && <p className="text-sm text-destructive">{editError}</p>}
          <DialogFooter>
            <Button variant="outline" onClick={() => { setEditVehicle(null); setEditError('') }}>Cancel</Button>
            <Button onClick={saveEdit} disabled={updateMutation.isPending}>
              {updateMutation.isPending ? 'Saving...' : 'Save'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {lockingVehicle && (
        <LockVehicleDialog
          vehicle={lockingVehicle}
          submitting={lockMutation.isPending}
          onClose={() => setLockingVehicle(null)}
          onSubmit={(d) => lockMutation.mutate({ id: lockingVehicle.id, ...d })}
          onUnlock={() => unlockMutation.mutate(lockingVehicle.id)}
          unlocking={unlockMutation.isPending}
        />
      )}

      {archivingVehicle && (
        <ArchiveVehicleDialog
          vehicle={archivingVehicle}
          submitting={archiveMutation.isPending}
          onClose={() => setArchivingVehicle(null)}
          onSubmit={(d) => archiveMutation.mutate({ id: archivingVehicle.id, ...d })}
        />
      )}
    </div>
  )
}

// ── Sortable Header ──
function SortableHeader({
  col,
  label,
  current,
  dir,
  toggle,
}: {
  col: string
  label: string
  current: string
  dir: string
  toggle: (col: string) => void
}) {
  return (
    <TableHead
      className="cursor-pointer select-none"
      onClick={() => toggle(col)}
    >
      <span className="inline-flex items-center gap-1">
        {label}
        <ArrowUpDown
          className={`h-3 w-3 ${current === col ? 'text-foreground' : 'text-muted-foreground/50'}`}
        />
        {current === col && (
          <span className="text-[10px]">{dir === 'ASC' ? '\u2191' : '\u2193'}</span>
        )}
      </span>
    </TableHead>
  )
}

type CompanyKmConfig = {
  company_id: number
  company_name: string
  td_km_min: number
  td_km_max: number
  comodat_km_min: number
  comodat_km_max: number
  km_gap: number
}

// ── Itinerary Field with AI Auto-Fill ──
function ItineraryField({
  value,
  companyId,
  routeType,
  distanceKm,
  onChange,
}: {
  value: string
  companyId: number
  routeType: 'TD' | 'Comodat'
  distanceKm: number
  onChange: (val: string) => void
}) {
  const [generating, setGenerating] = useState(false)

  // Comodat manual routes as fallback
  const { data: routesData } = useQuery({
    queryKey: ['fp-routes', companyId, 'Comodat'],
    queryFn: () => foiParcursApi.getRoutes(companyId, 'Comodat'),
    enabled: !!companyId && routeType === 'Comodat',
    staleTime: 30_000,
  })

  const comodatRoutes = routesData?.routes ?? []

  const autoFill = async () => {
    // For Comodat: try manual list first, fall back to AI
    if (routeType === 'Comodat' && comodatRoutes.length > 0) {
      const random = comodatRoutes[Math.floor(Math.random() * comodatRoutes.length)]
      onChange(random.itinerary)
      return
    }

    // AI generation for both TD and Comodat (when no manual routes)
    setGenerating(true)
    try {
      const result = await foiParcursApi.generateItinerary(companyId, routeType, distanceKm)
      onChange(result.itinerary)
    } catch {
      // silent — user can type manually
    } finally {
      setGenerating(false)
    }
  }

  return (
    <div>
      <div className="flex items-center justify-between">
        <Label>Itinerary</Label>
        <Button
          variant="ghost"
          size="sm"
          className="h-6 text-xs gap-1"
          onClick={autoFill}
          disabled={generating}
        >
          <Sparkles className="h-3.5 w-3.5" />
          {generating ? 'Generating...' : `Auto-fill (${routeType})`}
        </Button>
      </div>
      <Textarea
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={`Click Auto-fill to generate a ${routeType} route or type manually...`}
        maxLength={500}
        rows={2}
        className="mt-1"
      />
      <span className="text-xs text-muted-foreground">
        {value.length}/500
      </span>
    </div>
  )
}

export function SettingsTab({ documentType = 'sales', companyId }: { documentType?: DocType; companyId?: number } = {}) {
  const isService = documentType !== 'sales'
  const queryClient = useQueryClient()
  const [editId, setEditId] = useState<number | null>(null)
  const [editData, setEditData] = useState<{ td_km_min: number; td_km_max: number; comodat_km_min: number; comodat_km_max: number; km_gap: number }>({ td_km_min: 5, td_km_max: 50, comodat_km_min: 10, comodat_km_max: 200, km_gap: 20 })
  const [saveSuccess, setSaveSuccess] = useState<number | null>(null)

  const { data: companiesData } = useQuery({
    queryKey: ['fp-companies'],
    queryFn: () => foiParcursApi.getCompanies(),
    staleTime: 60_000,
  })

  const { data: configsData, isLoading } = useQuery({
    queryKey: ['fp-km-configs'],
    queryFn: () => foiParcursApi.getKmConfigs(),
    staleTime: 30_000,
  })

  const updateMutation = useMutation({
    mutationFn: ({ company_id, data }: { company_id: number; data: { td_km_min: number; td_km_max: number; comodat_km_min: number; comodat_km_max: number; km_gap: number } }) =>
      foiParcursApi.updateKmConfig(company_id, data),
    onSuccess: (_, variables) => {
      setEditId(null)
      setEditData({ td_km_min: 5, td_km_max: 50, comodat_km_min: 10, comodat_km_max: 200, km_gap: 20 })
      setSaveSuccess(variables.company_id)
      setTimeout(() => setSaveSuccess(null), 2000)
      queryClient.invalidateQueries({ queryKey: ['fp-km-configs'] })
    },
  })

  // Merge companies with their configs (show all companies, defaults if no config yet)
  const rows: CompanyKmConfig[] = (companiesData?.companies ?? []).map((c) => {
    const cfg = configsData?.configs?.find((k) => k.company_id === c.id)
    return {
      company_id: c.id,
      company_name: c.company,
      td_km_min: cfg?.td_km_min ?? 5,
      td_km_max: cfg?.td_km_max ?? 50,
      comodat_km_min: cfg?.comodat_km_min ?? 10,
      comodat_km_max: cfg?.comodat_km_max ?? 200,
      km_gap: cfg?.km_gap ?? 20,
    }
  })

  const startEdit = (row: CompanyKmConfig) => {
    setEditId(row.company_id)
    setEditData({
      td_km_min: row.td_km_min,
      td_km_max: row.td_km_max,
      comodat_km_min: row.comodat_km_min,
      comodat_km_max: row.comodat_km_max,
      km_gap: row.km_gap,
    })
  }

  const saveEdit = () => {
    if (!editId) return
    updateMutation.mutate({
      company_id: editId,
      data: {
        td_km_min: editData.td_km_min,
        td_km_max: editData.td_km_max,
        comodat_km_min: editData.comodat_km_min,
        comodat_km_max: editData.comodat_km_max,
        km_gap: editData.km_gap,
      },
    })
  }

  return (
    <div className="space-y-8">
      {/* Section 1: KM Limits — Vânzări/general context only */}
      {!isService && (
      <div className="space-y-4">
        <div className="flex items-center gap-2">
          <Settings className="h-5 w-5 text-muted-foreground" />
          <h3 className="text-lg font-semibold">Route KM Limits per Company</h3>
        </div>
        <p className="text-sm text-muted-foreground">
          Min/max KM range for TD and Comodat routes when distributing KM across a batch.
        </p>

        {isLoading ? (
          <TableSkeleton rows={4} columns={6} />
        ) : !rows.length ? (
          <EmptyState
            icon={<Settings className="h-10 w-10" />}
            title="No companies found"
            description="Add companies to configure route KM limits."
          />
        ) : (
          <Card className="overflow-hidden py-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Company</TableHead>
                  <TableHead className="text-center" colSpan={2}>
                    <Badge variant="default" className="font-normal">TD</Badge>{' '}
                    KM Range
                  </TableHead>
                  <TableHead className="text-center" colSpan={2}>
                    <Badge variant="secondary" className="font-normal">Comodat</Badge>{' '}
                    KM Range
                  </TableHead>
                  <TableHead className="text-center">Gap ±</TableHead>
                  <TableHead className="w-[100px]">Actions</TableHead>
                </TableRow>
                <TableRow className="border-b-0">
                  <TableHead />
                  <TableHead className="text-center text-xs text-muted-foreground">Min</TableHead>
                  <TableHead className="text-center text-xs text-muted-foreground">Max</TableHead>
                  <TableHead className="text-center text-xs text-muted-foreground">Min</TableHead>
                  <TableHead className="text-center text-xs text-muted-foreground">Max</TableHead>
                  <TableHead className="text-center text-xs text-muted-foreground">km</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((row) =>
                  editId === row.company_id ? (
                    <TableRow key={row.company_id} className="bg-muted/30">
                      <TableCell className="font-medium">{row.company_name}</TableCell>
                      <TableCell>
                        <Input
                          className="h-8 w-20 text-center mx-auto"
                          type="number"
                          min={1}
                          value={editData.td_km_min}
                          onChange={(e) => setEditData((p) => ({ ...p, td_km_min: Number(e.target.value) }))}
                        />
                      </TableCell>
                      <TableCell>
                        <Input
                          className="h-8 w-20 text-center mx-auto"
                          type="number"
                          min={1}
                          value={editData.td_km_max}
                          onChange={(e) => setEditData((p) => ({ ...p, td_km_max: Number(e.target.value) }))}
                        />
                      </TableCell>
                      <TableCell>
                        <Input
                          className="h-8 w-20 text-center mx-auto"
                          type="number"
                          min={1}
                          value={editData.comodat_km_min}
                          onChange={(e) => setEditData((p) => ({ ...p, comodat_km_min: Number(e.target.value) }))}
                        />
                      </TableCell>
                      <TableCell>
                        <Input
                          className="h-8 w-20 text-center mx-auto"
                          type="number"
                          min={1}
                          value={editData.comodat_km_max}
                          onChange={(e) => setEditData((p) => ({ ...p, comodat_km_max: Number(e.target.value) }))}
                        />
                      </TableCell>
                      <TableCell>
                        <Input
                          className="h-8 w-16 text-center mx-auto"
                          type="number"
                          min={0}
                          value={editData.km_gap}
                          onChange={(e) => setEditData((p) => ({ ...p, km_gap: Number(e.target.value) }))}
                        />
                      </TableCell>
                      <TableCell>
                        <div className="flex gap-1">
                          <Button variant="ghost" size="sm" onClick={saveEdit} disabled={updateMutation.isPending}>
                            <Save className="h-4 w-4 text-green-600" />
                          </Button>
                          <Button variant="ghost" size="sm" onClick={() => setEditId(null)}>
                            <XIcon className="h-4 w-4" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ) : (
                    <TableRow key={row.company_id}>
                      <TableCell className="font-medium">{row.company_name}</TableCell>
                      <TableCell className="text-center">{row.td_km_min} km</TableCell>
                      <TableCell className="text-center">{row.td_km_max} km</TableCell>
                      <TableCell className="text-center">{row.comodat_km_min} km</TableCell>
                      <TableCell className="text-center">{row.comodat_km_max} km</TableCell>
                      <TableCell className="text-center">±{row.km_gap} km</TableCell>
                      <TableCell>
                        <div className="flex gap-1 items-center">
                          <Button variant="ghost" size="sm" onClick={() => startEdit(row)}>
                            <Pencil className="h-4 w-4" />
                          </Button>
                          {saveSuccess === row.company_id && (
                            <Check className="h-4 w-4 text-green-500" />
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  )
                )}
              </TableBody>
            </Table>
          </Card>
        )}
      </div>

      )}

      {/* Section 2: Company config — shows sales cards (location/comodat) in
          Vânzări, the courtesy default-policy card in Mașini de curtoazie. */}
      <RoutesSettings companies={companiesData?.companies ?? []} documentType={documentType} headerCompanyId={companyId} />

      {/* Section 3: Lockout reasons (Motive blocare) — Vânzări/general only */}
      {!isService && <LockoutReasonsSettings />}

      {/* Section 4: Archive reasons (Motive arhivare) — Vânzări/general only */}
      {!isService && <ArchiveReasonsSettings />}

      {/* Section 5: Service contract setup (per company+brand) — Mașini de curtoazie only.
          Uses the header-selected company; no separate picker. */}
      {isService && <ContractConfigSection companyId={companyId} />}
      {isService && <RentalTariffsSection companyId={companyId} />}
    </div>
  )
}

// ── Lockout Reasons Settings — configurable "Motive blocare" ──
function LockoutReasonsSettings() {
  const queryClient = useQueryClient()
  const [newLabel, setNewLabel] = useState('')
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['fp-lockout-reasons'] })
    queryClient.invalidateQueries({ queryKey: ['fp-lockout-reasons', 'active'] })
  }

  const { data, isLoading } = useQuery({
    queryKey: ['fp-lockout-reasons', 'all'],
    queryFn: () => foiParcursApi.getLockoutReasons(false),
    staleTime: 30_000,
  })
  const reasons = data?.reasons ?? []

  const createMut = useMutation({
    mutationFn: (label: string) => foiParcursApi.createLockoutReason({ label, sort_order: reasons.length + 1 }),
    onSuccess: () => { setNewLabel(''); invalidate() },
  })

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <Lock className="h-5 w-5 text-muted-foreground" />
        <h3 className="text-lg font-semibold">Motive blocare</h3>
      </div>
      <p className="text-sm text-muted-foreground">
        Motivele disponibile când blochezi o mașină în parcul auto. Redenumește, reordonează sau dezactivează-le
        (dezactivarea le ascunde la blocări noi fără a afecta mașinile deja blocate).
      </p>

      <Card className="p-4 space-y-3 max-w-2xl">
        {/* Add new */}
        <div className="flex items-end gap-2">
          <div className="flex-1 space-y-1">
            <Label className="text-xs">Motiv nou</Label>
            <Input
              value={newLabel}
              onChange={(e) => setNewLabel(e.target.value)}
              placeholder="Ex: Rezervat, Vândut…"
              onKeyDown={(e) => { if (e.key === 'Enter' && newLabel.trim()) createMut.mutate(newLabel.trim()) }}
            />
          </div>
          <Button onClick={() => createMut.mutate(newLabel.trim())} disabled={!newLabel.trim() || createMut.isPending}>
            <Plus className="h-4 w-4 mr-1" /> Adaugă
          </Button>
        </div>

        {/* List */}
        {isLoading ? (
          <p className="text-sm text-muted-foreground py-4">Se încarcă…</p>
        ) : reasons.length === 0 ? (
          <p className="text-sm text-muted-foreground py-4">Niciun motiv configurat.</p>
        ) : (
          <div className="divide-y">
            {reasons.map((r) => (
              <LockoutReasonRow key={r.id} reason={r} onSaved={invalidate} />
            ))}
          </div>
        )}
      </Card>
    </div>
  )
}

function LockoutReasonRow({ reason, onSaved }: { reason: import('@/types/foiParcurs').LockoutReason; onSaved: () => void }) {
  const [label, setLabel] = useState(reason.label)
  const [order, setOrder] = useState(String(reason.sort_order))
  const dirty = label.trim() !== reason.label || Number(order) !== reason.sort_order

  const saveMut = useMutation({
    mutationFn: (patch: { label?: string; sort_order?: number; is_active?: boolean }) =>
      foiParcursApi.updateLockoutReason(reason.id, patch),
    onSuccess: onSaved,
  })

  return (
    <div className={`flex items-center gap-2 py-2${!reason.is_active ? ' opacity-60' : ''}`}>
      <Input value={label} onChange={(e) => setLabel(e.target.value)} className="flex-1 h-8 text-sm" />
      <Input
        type="number"
        value={order}
        onChange={(e) => setOrder(e.target.value)}
        className="h-8 w-16 text-sm"
        title="Ordine"
      />
      {reason.is_active
        ? <Badge variant="outline" className="text-[10px]">Activ</Badge>
        : <Badge variant="secondary" className="text-[10px]">Inactiv</Badge>}
      <Button
        size="sm"
        variant="outline"
        className="h-8"
        disabled={!dirty || !label.trim() || saveMut.isPending}
        onClick={() => saveMut.mutate({ label: label.trim(), sort_order: Number(order) || 0 })}
      >
        Salvează
      </Button>
      <Button
        size="sm"
        variant="ghost"
        className="h-8 text-xs"
        disabled={saveMut.isPending}
        onClick={() => saveMut.mutate({ is_active: !reason.is_active })}
      >
        {reason.is_active ? 'Dezactivează' : 'Activează'}
      </Button>
    </div>
  )
}

// ── Archive Reasons Settings — configurable "Motive arhivare" ──
function ArchiveReasonsSettings() {
  const queryClient = useQueryClient()
  const [newLabel, setNewLabel] = useState('')
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['fp-archive-reasons'] })
    queryClient.invalidateQueries({ queryKey: ['fp-archive-reasons', 'active'] })
  }

  const { data, isLoading } = useQuery({
    queryKey: ['fp-archive-reasons', 'all'],
    queryFn: () => foiParcursApi.getArchiveReasons(false),
    staleTime: 30_000,
  })
  const reasons = data?.reasons ?? []

  const createMut = useMutation({
    mutationFn: (label: string) => foiParcursApi.createArchiveReason({ label, sort_order: reasons.length + 1 }),
    onSuccess: () => { setNewLabel(''); invalidate() },
  })

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <Archive className="h-5 w-5 text-muted-foreground" />
        <h3 className="text-lg font-semibold">Motive arhivare</h3>
      </div>
      <p className="text-sm text-muted-foreground">
        Motivele disponibile când arhivezi o mașină din parcul auto. Redenumește, reordonează sau dezactivează-le
        (dezactivarea le ascunde la arhivări noi fără a afecta mașinile deja arhivate).
      </p>

      <Card className="p-4 space-y-3 max-w-2xl">
        {/* Add new */}
        <div className="flex items-end gap-2">
          <div className="flex-1 space-y-1">
            <Label className="text-xs">Motiv nou</Label>
            <Input
              value={newLabel}
              onChange={(e) => setNewLabel(e.target.value)}
              placeholder="Ex: Vândut, Casat…"
              onKeyDown={(e) => { if (e.key === 'Enter' && newLabel.trim()) createMut.mutate(newLabel.trim()) }}
            />
          </div>
          <Button onClick={() => createMut.mutate(newLabel.trim())} disabled={!newLabel.trim() || createMut.isPending}>
            <Plus className="h-4 w-4 mr-1" /> Adaugă
          </Button>
        </div>

        {/* List */}
        {isLoading ? (
          <p className="text-sm text-muted-foreground py-4">Se încarcă…</p>
        ) : reasons.length === 0 ? (
          <p className="text-sm text-muted-foreground py-4">Niciun motiv configurat.</p>
        ) : (
          <div className="divide-y">
            {reasons.map((r) => (
              <ArchiveReasonRow key={r.id} reason={r} onSaved={invalidate} />
            ))}
          </div>
        )}
      </Card>
    </div>
  )
}

function ArchiveReasonRow({ reason, onSaved }: { reason: import('@/types/foiParcurs').ArchiveReason; onSaved: () => void }) {
  const [label, setLabel] = useState(reason.label)
  const [order, setOrder] = useState(String(reason.sort_order))
  const dirty = label.trim() !== reason.label || Number(order) !== reason.sort_order

  const saveMut = useMutation({
    mutationFn: (patch: { label?: string; sort_order?: number; is_active?: boolean }) =>
      foiParcursApi.updateArchiveReason(reason.id, patch),
    onSuccess: onSaved,
  })

  return (
    <div className={`flex items-center gap-2 py-2${!reason.is_active ? ' opacity-60' : ''}`}>
      <Input value={label} onChange={(e) => setLabel(e.target.value)} className="flex-1 h-8 text-sm" />
      <Input
        type="number"
        value={order}
        onChange={(e) => setOrder(e.target.value)}
        className="h-8 w-16 text-sm"
        title="Ordine"
      />
      {reason.is_active
        ? <Badge variant="outline" className="text-[10px]">Activ</Badge>
        : <Badge variant="secondary" className="text-[10px]">Inactiv</Badge>}
      <Button
        size="sm"
        variant="outline"
        className="h-8"
        disabled={!dirty || !label.trim() || saveMut.isPending}
        onClick={() => saveMut.mutate({ label: label.trim(), sort_order: Number(order) || 0 })}
      >
        Salvează
      </Button>
      <Button
        size="sm"
        variant="ghost"
        className="h-8 text-xs"
        disabled={saveMut.isPending}
        onClick={() => saveMut.mutate({ is_active: !reason.is_active })}
      >
        {reason.is_active ? 'Dezactivează' : 'Activează'}
      </Button>
    </div>
  )
}

// ── Routes Settings — per-company itinerary list ──
export function RoutesSettings({ companies, documentType = 'sales', headerCompanyId }: { companies: { id: number; company: string }[]; documentType?: DocType; headerCompanyId?: number }) {
  const isService = documentType !== 'sales'
  const queryClient = useQueryClient()
  const [selectedCompany, setSelectedCompany] = useState<string>('')
  const [newComodatRoute, setNewComodatRoute] = useState('')
  const [newComodatKm, setNewComodatKm] = useState('')

  // Company config (base location, td radius, comodat avg km) + Service
  // (Mașini de curtoazie) default rental-pricing policy — the 4 svc_* fields
  // are strings so the inputs can be genuinely blank (⇒ send null, meaning
  // "no company default"; a per-car value on fp_vehicles still wins either way).
  const [configForm, setConfigForm] = useState({
    base_location: '', td_radius_km: 50, comodat_avg_km: 150,
    svc_km_included_day: '', svc_extra_km_eur: '', svc_deposit_eur: '', svc_franchise_eur: '',
  })
  const [configSaved, setConfigSaved] = useState(false)

  // Service context is bound to the header-selected company (no separate picker);
  // Sales keeps its own company selector (KM/itinerary is an all-companies admin view).
  const companyId = isService ? (headerCompanyId ?? null) : (selectedCompany ? Number(selectedCompany) : null)

  const { data: configData } = useQuery({
    queryKey: ['fp-company-config', companyId],
    queryFn: () => foiParcursApi.getCompanyConfig(companyId!),
    enabled: !!companyId,
    staleTime: 30_000,
  })

  // Update form when config data arrives
  const loadedConfig = configData?.config
  useEffect(() => {
    if (loadedConfig) {
      setConfigForm({
        base_location: loadedConfig.base_location || '',
        td_radius_km: loadedConfig.td_radius_km || 50,
        comodat_avg_km: loadedConfig.comodat_avg_km || 150,
        svc_km_included_day: loadedConfig.svc_km_included_day != null ? String(loadedConfig.svc_km_included_day) : '',
        svc_extra_km_eur: loadedConfig.svc_extra_km_eur != null ? String(loadedConfig.svc_extra_km_eur) : '',
        svc_deposit_eur: loadedConfig.svc_deposit_eur != null ? String(loadedConfig.svc_deposit_eur) : '',
        svc_franchise_eur: loadedConfig.svc_franchise_eur != null ? String(loadedConfig.svc_franchise_eur) : '',
      })
    }
  }, [loadedConfig])

  const { data: routesData, isLoading } = useQuery({
    queryKey: ['fp-routes', companyId],
    queryFn: () => foiParcursApi.getRoutes(companyId!, 'Comodat'),
    enabled: !!companyId,
    staleTime: 30_000,
  })

  const comodatRoutes = routesData?.routes ?? []

  const configMutation = useMutation({
    mutationFn: () => foiParcursApi.updateCompanyConfig(companyId!, {
      base_location: configForm.base_location,
      td_radius_km: configForm.td_radius_km,
      comodat_avg_km: configForm.comodat_avg_km,
      svc_km_included_day: configForm.svc_km_included_day.trim() === '' ? null : Number(configForm.svc_km_included_day),
      svc_extra_km_eur: configForm.svc_extra_km_eur.trim() === '' ? null : Number(configForm.svc_extra_km_eur),
      svc_deposit_eur: configForm.svc_deposit_eur.trim() === '' ? null : Number(configForm.svc_deposit_eur),
      svc_franchise_eur: configForm.svc_franchise_eur.trim() === '' ? null : Number(configForm.svc_franchise_eur),
    }),
    onSuccess: () => {
      setConfigSaved(true)
      setTimeout(() => setConfigSaved(false), 2000)
      queryClient.invalidateQueries({ queryKey: ['fp-company-config', companyId] })
    },
  })

  const addComodatMutation = useMutation({
    mutationFn: () =>
      foiParcursApi.addRoute(companyId!, {
        route_type: 'Comodat',
        itinerary: newComodatRoute.trim(),
        estimated_km: newComodatKm ? Number(newComodatKm) : undefined,
      }),
    onSuccess: () => {
      setNewComodatRoute('')
      setNewComodatKm('')
      queryClient.invalidateQueries({ queryKey: ['fp-routes', companyId] })
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (routeId: number) => foiParcursApi.deleteRoute(routeId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['fp-routes', companyId] })
    },
  })

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        <MapPin className="h-5 w-5 text-muted-foreground" />
        <h3 className="text-lg font-semibold">
          {isService ? 'Mașini de curtoazie — politică companie' : 'Itinerary Routes per Company'}
        </h3>
      </div>
      <p className="text-sm text-muted-foreground">
        {isService
          ? 'Valori implicite de închiriere folosite când mașina de curtoazie nu are propriile setări (pentru compania selectată în antet).'
          : 'Set the company base location for AI-generated TD routes (streets and landmarks within radius). Manually configure Comodat routes for longer inter-city trips.'}
      </p>

      {!isService && (
        <div className="max-w-sm">
          <Label>Company</Label>
          <Select value={selectedCompany} onValueChange={setSelectedCompany}>
            <SelectTrigger>
              <SelectValue placeholder="Select a company..." />
            </SelectTrigger>
            <SelectContent>
              {companies.map((c) => (
                <SelectItem key={c.id} value={String(c.id)}>{c.company}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      )}

      {companyId && (
        <div className="space-y-4">
          {/* Company Location Config — Sales/general context only */}
          {!isService && (
          <Card className="p-5 space-y-4">
            <div className="flex items-center gap-2 text-sm font-medium">
              <MapPin className="h-4 w-4 text-muted-foreground" />
              Company Location & Radius
            </div>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div className="space-y-1.5">
                <Label className="text-xs">Base Location</Label>
                <Input
                  value={configForm.base_location}
                  onChange={(e) => setConfigForm((p) => ({ ...p, base_location: e.target.value }))}
                  placeholder="e.g., Cluj-Napoca"
                />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">TD Radius (km)</Label>
                <Input
                  type="number"
                  min={1}
                  value={configForm.td_radius_km}
                  onChange={(e) => setConfigForm((p) => ({ ...p, td_radius_km: Number(e.target.value) }))}
                />
                <span className="text-xs text-muted-foreground">
                  AI generates TD routes within this radius
                </span>
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Comodat Avg KM</Label>
                <Input
                  type="number"
                  min={1}
                  value={configForm.comodat_avg_km}
                  onChange={(e) => setConfigForm((p) => ({ ...p, comodat_avg_km: Number(e.target.value) }))}
                />
                <span className="text-xs text-muted-foreground">
                  Average distance for Comodat routes
                </span>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                onClick={() => configMutation.mutate()}
                disabled={configMutation.isPending}
              >
                <Save className="mr-1.5 h-4 w-4" />
                {configMutation.isPending ? 'Saving...' : 'Save'}
              </Button>
              {configSaved && (
                <span className="text-sm text-green-600 flex items-center gap-1">
                  <Check className="h-4 w-4" /> Saved
                </span>
              )}
            </div>

            {/* TD info box */}
            <div className="rounded-lg bg-muted/50 p-3 text-sm text-muted-foreground flex items-start gap-2">
              <Sparkles className="h-4 w-4 mt-0.5 shrink-0" />
              <div>
                <span className="font-medium text-foreground">TD routes are AI-generated.</span>{' '}
                When filling a TD contract, the auto-fill uses the base location and radius to generate
                realistic itineraries using real streets and landmarks around{' '}
                {configForm.base_location || 'the city'}.
              </div>
            </div>
          </Card>
          )}

          {/* Service (Mașini de curtoazie) default rental-pricing policy —
              fallback for any per-car svc_* field left blank (S6). Service context only. */}
          {isService && (
          <Card className="p-5 space-y-4">
            <div className="flex items-center gap-2 text-sm font-medium">
              <Badge variant="secondary">Service</Badge>
              Politică implicită mașini de curtoazie
            </div>
            <p className="text-xs text-muted-foreground">
              Valori implicite folosite când mașina nu are propriile setări (Stoc → Editare mașină).
            </p>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="space-y-1.5">
                <Label className="text-xs">Km incluși/zi</Label>
                <Input
                  type="number"
                  min={0}
                  value={configForm.svc_km_included_day}
                  onChange={(e) => setConfigForm((p) => ({ ...p, svc_km_included_day: e.target.value }))}
                  placeholder="ex. 100"
                />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Extra km (€)</Label>
                <Input
                  type="number"
                  min={0}
                  step="0.01"
                  value={configForm.svc_extra_km_eur}
                  onChange={(e) => setConfigForm((p) => ({ ...p, svc_extra_km_eur: e.target.value }))}
                  placeholder="ex. 0.5"
                />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Garanție (€)</Label>
                <Input
                  type="number"
                  min={0}
                  step="0.01"
                  value={configForm.svc_deposit_eur}
                  onChange={(e) => setConfigForm((p) => ({ ...p, svc_deposit_eur: e.target.value }))}
                  placeholder="ex. 500"
                />
              </div>
              <div className="space-y-1.5">
                <Label className="text-xs">Franșiză (€)</Label>
                <Input
                  type="number"
                  min={0}
                  step="0.01"
                  value={configForm.svc_franchise_eur}
                  onChange={(e) => setConfigForm((p) => ({ ...p, svc_franchise_eur: e.target.value }))}
                  placeholder="ex. 1000"
                />
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                onClick={() => configMutation.mutate()}
                disabled={configMutation.isPending}
              >
                <Save className="mr-1.5 h-4 w-4" />
                {configMutation.isPending ? 'Saving...' : 'Save'}
              </Button>
              {configSaved && (
                <span className="text-sm text-green-600 flex items-center gap-1">
                  <Check className="h-4 w-4" /> Saved
                </span>
              )}
            </div>
          </Card>

          )}

          {/* Comodat Routes (manual) — Sales/general context only */}
          {!isService && (
          <Card className="p-5 space-y-4">
            <div className="flex items-center gap-2 text-sm font-medium">
              <Badge variant="secondary">Comodat</Badge>
              Comodat Routes
              {configForm.comodat_avg_km > 0 && (
                <span className="text-xs text-muted-foreground font-normal">
                  avg ~{configForm.comodat_avg_km}km
                </span>
              )}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (newComodatRoute.trim()) addComodatMutation.mutate()
              }}
              className="flex gap-2"
            >
              <Input
                value={newComodatRoute}
                onChange={(e) => setNewComodatRoute(e.target.value)}
                placeholder={configForm.base_location
                  ? `e.g., ${configForm.base_location} - Oradea - ${configForm.base_location}`
                  : 'e.g., Cluj-Napoca - Oradea - Cluj-Napoca'}
                className="flex-1"
              />
              <Input
                type="number"
                min={1}
                value={newComodatKm}
                onChange={(e) => setNewComodatKm(e.target.value)}
                placeholder="Est. KM"
                className="w-28"
              />
              <Button type="submit" size="sm" disabled={!newComodatRoute.trim() || addComodatMutation.isPending}>
                <Plus className="mr-1.5 h-4 w-4" />
                Add
              </Button>
            </form>

            {isLoading ? (
              <TableSkeleton rows={2} columns={2} />
            ) : !comodatRoutes.length ? (
              <p className="text-sm text-muted-foreground py-2 text-center">
                No Comodat routes yet.
              </p>
            ) : (
              <div className="space-y-2">
                {comodatRoutes.map((r) => (
                  <div key={r.id} className="flex items-center justify-between rounded-md border px-3 py-2">
                    <div className="flex items-center gap-2 text-sm">
                      <Route className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                      {r.itinerary}
                      {r.estimated_km && (
                        <Badge variant="outline" className="text-xs ml-1">
                          ~{r.estimated_km} km
                        </Badge>
                      )}
                    </div>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-destructive hover:text-destructive shrink-0"
                      onClick={() => deleteMutation.mutate(r.id)}
                      disabled={deleteMutation.isPending}
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </Card>
          )}
        </div>
      )}
    </div>
  )
}
