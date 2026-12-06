import { api } from './client'

// ── Tenant switcher (GET /api/logistics/companies) ─────────────────────
// The acting company every Parc read sends as `company_id`: a number, the
// literal 'all' (Toate Companiile), or null to omit it (backend falls back
// to the caller's own company). Mirrors carpark's companyScope.
export type LogisticsCompanyScope = number | 'all' | null

export interface LogisticsCompany {
  id: number
  name: string
}

// Append the tenant scope to a params object when one is set. Kept as a
// single helper so every read method scopes identically.
function withScope(
  params: Record<string, string>,
  scope?: LogisticsCompanyScope,
): Record<string, string> {
  if (scope != null) params.company_id = String(scope)
  return params
}

// ── Parc register (GET /api/logistics/vehicles) ────────────────────────
// Mirrors jarvis/logistics/repositories/vehicle_repository.py::list_vehicles
// row shape: the 8 display columns (vehicul/comanda/locatie/pozitie/
// destinatie/etapa_parc/predare/vin) plus the raw ids a row-click needs.
export interface ParcVehicleRow {
  id: number
  vehicul: string | null
  comanda: string
  locatie: string | null
  pozitie: string | null
  destinatie: string | null
  etapa_parc: string
  predare: string
  vin: string | null
  location_id: number | null
  position_id: number | null
  /** Soonest non-finalized task with a due date, or null. */
  next_task: { action: string | null; due_at: string | null } | null
  /** Worst document-expiry status across the car's documents. */
  doc_alert: 'none' | 'expiring' | 'expired'
  doc_alert_label: string | null
  /** unticked destination-checklist items (warning-only stage gate). */
  checklist_remaining: number
  /** Task 12: 'Asociat' or 'În clarificare' (unmatched reception marker). */
  association_status: string
  /** Task 12: a CMR repair is still open on this car. */
  has_open_cmr_repair: boolean
  /** Task 12: blocked for delivery (predare 'Blocat' OR an open CMR repair). */
  delivery_blocked: boolean
}

export type ParcSortDir = 'asc' | 'desc'

// Keep in sync with _VEHICLE_SORT_COLUMNS in vehicle_repository.py.
export type ParcSortColumn =
  | 'vehicul'
  | 'comanda'
  | 'locatie'
  | 'pozitie'
  | 'destinatie'
  | 'etapa_parc'
  | 'predare'
  | 'vin'

export interface ListVehiclesFilters {
  q?: string
  location_id?: number
  destinatie?: string
  etapa?: string
  predare?: string
  sort?: ParcSortColumn | string
  dir?: ParcSortDir
  /** Task 12: only cars blocked for delivery ("Cu blocaje de livrare"). */
  blocked?: boolean
}

// ── Kanban board (GET /api/logistics/board) ─────────────────────────────
// Mirrors jarvis/logistics/repositories/task_repository.py::get_board
// response shape: a dict keyed by the 4 fixed-order statuses (BOARD_STATUSES
// there / KANBAN_STATUSES in Kanban.helpers.ts here), each a list of card
// dicts. Card shape is exactly these 9 fields -- Task 8's move handler
// relies on `id` (plus the column a card is currently rendered under for
// its "current status"), so this must not drift from the backend's SELECT.
export interface KanbanCard {
  id: number
  title: string
  type: string
  vehicle_id: number
  vehicle_model: string | null
  order_ref: string
  destinatie: string | null
  location_name: string | null
  position_code: string | null
  assignee: string | null
  due_at: string | null
  /** Task 12: the card's Flux-01 flow step (null for generic tasks). */
  flow_step: string | null
  /** Task 12: a step this card depends on is still open → show a lock. */
  dependency_open: boolean
}

export type KanbanBoardStatus = 'De făcut' | 'În lucru' | 'Blocat' | 'Finalizat'

export type KanbanBoardDict = Partial<Record<KanbanBoardStatus, KanbanCard[]>>

export interface GetBoardFilters {
  q?: string
  location_id?: number
  assignee?: string
}

// ── Move engine (POST /api/logistics/tasks/:id/move) ───────────────────
// Mirrors jarvis/logistics/services/moves.py::move_task's ctx shape --
// `block` is required only when `to_status === 'Blocat'` (both fields
// non-empty); `reception` is required only when moving a `Recepție` task to
// `Finalizat` ("Confirmă recepția" -- Task 9, all 5 fields non-empty, else
// the backend rejects with `MoveError('reception_incomplete')`); `measured`
// is required only when moving an `Îngrijire` task to `Finalizat`
// (measured-result gate -- Task 10, `value` a real number + non-empty
// `unit`, else `MoveError('measured_result_required')`). Omit whichever one
// doesn't apply to the transition being made.
/** One inspection-checklist line in a reception payload (Flux 01, R4) —
 * populated from the destinatie template, `done` ticked by the receiver. */
export interface ReceptionChecklistItem {
  item: string
  done: boolean
}

export interface MoveTaskContext {
  block?: { responsible: string; next_action: string }
  reception?: {
    vin: string
    location_id: number
    position_id: number
    keys: number
    condition: string
    // Flux 01 (Task 2, backend-enforced): a signed CMR document id
    // (reception_requires_cmr), the completed inspection checklist
    // (reception_checklist_incomplete), and the damage toggle — when set (or
    // condition === 'Cu daună') the backend requires a photographed CMR
    // damage (reception_damage_incomplete). The yard reception UI that
    // collects these lands in Task 10.
    cmr_document_id?: number
    checklist?: ReceptionChecklistItem[]
    has_damage?: boolean
  }
  measured?: { value: number; unit: string }
}

// Returned task shape is the raw logistics_tasks row (TaskRepository.
// update_task's RETURNING *) -- wider than KanbanCard, but callers here
// only need to know the move succeeded before refetching the board.
export interface MovedTask {
  id: number
  status: KanbanBoardStatus
  block_reason: string | null
  block_next_action: string | null
  [key: string]: unknown
}

// ── Azi dashboard (GET /api/logistics/today) ────────────────────────────
// Mirrors jarvis/logistics/repositories/dashboard_repository.py::today's
// return dict exactly -- see that module's docstring for field semantics
// (today-filter, company-scoping, etc).

// Same 9-field card shape as KanbanCard, plus `status` -- the Azi dashboard
// mixes multiple statuses into one list (agenda/activitati_azi), unlike the
// board's per-column grouping, so status must travel with each card.
export interface DashboardTaskCard {
  id: number
  title: string
  type: string
  status: KanbanBoardStatus
  vehicle_model: string | null
  order_ref: string
  location_name: string | null
  position_code: string | null
  assignee: string | null
  due_at: string | null
}

/** Task 12: Flux-01 attention counts shown as a second stat-card row. */
export interface DashboardFluxCounts {
  receptii_in_clarificare: number
  reparatii_cmr_deschise: number
  preaviz_scurt: number
  livrari_2_zile_cu_blocaje: number
}

export interface DashboardSnapshot {
  activitati_azi: DashboardTaskCard[]
  masini_in_custodie: number
  programari_azi: number
  blocaje: number
  situatia_parcului: Record<string, number>
  agenda: DashboardTaskCard[]
  activitate_in_lucru: DashboardTaskCard | null
  flux: DashboardFluxCounts
}

// ── Calendar (GET /api/logistics/calendar) ──────────────────────────────
// Mirrors jarvis/logistics/repositories/task_repository.py::list_appointments
// response shape -- see that method's docstring for the `resource` field's
// derivation (assignee + type, or just type when there's no assignee).
export interface CalendarAppointment {
  id: number
  title: string
  type: string
  vehicle_model: string | null
  order_ref: string
  /** YYYY-MM-DD, the day due_at falls on. */
  day: string
  /** Full due_at ISO timestamp, or null -- list_appointments never returns
   * a row with a null due_at, but the field stays nullable for defensive
   * parsing on the frontend. */
  time: string | null
  resource: string
}

export interface GetCalendarRange {
  from: string // YYYY-MM-DD
  to: string // YYYY-MM-DD
}

// ── Task create (POST /api/logistics/tasks) ─────────────────────────────
// Mirrors jarvis/logistics/routes/tasks.py::create_task_route's body/
// response contract -- the minimal create path backing the Calendar tab's
// "Programare nouă" dialog.
export interface CreateTaskPayload {
  vehicle_id: number
  action: string
  type: string
  assignee?: string
  due_at?: string
  /** null/absent = one-time; N = recurring every N days. */
  recurrence_days?: number
  status?: string
}

// Returned task shape is the raw logistics_tasks row (TaskRepository.
// create_task's RETURNING *) -- same note as MovedTask above.
export interface CreatedTask {
  id: number
  [key: string]: unknown
}

// ── Setări → Reguli Dispo (mapping rules CRUD) ──────────────────────────
// Mirrors jarvis/logistics/repositories/mapping_rule_repository.py's row
// shape (logistics_mapping_rules) -- the tenant-scoped rule list the
// Setări → Reguli Dispo tab edits (GET/POST /api/logistics/rules,
// PUT/DELETE /api/logistics/rules/:id, see jarvis/logistics/routes/
// rules.py). The first GET for a company with no rules yet seeds the two
// defaults ("Transport către parc" / "Actualizare ETA") before returning.
export type MappingRuleMode = 'Simulare' | 'Activ'

export interface MappingRule {
  id: number
  company_id: number
  name: string | null
  trigger_code: string
  actions: Record<string, unknown>
  rev: number
  mode: MappingRuleMode
  is_active: boolean
  created_by: number | null
  created_at: string
  updated_at: string
}

// Body for both create (trigger_code required server-side) and update
// (every field optional -- a patch only touches what's present).
export interface MappingRulePayload {
  name?: string
  trigger_code?: string
  actions?: Record<string, unknown>
  rev?: number
  mode?: MappingRuleMode
  is_active?: boolean
}

// ── Setări → Locații (locations + nested positions CRUD) ───────────────
// Mirrors jarvis/logistics/repositories/location_repository.py's two row
// shapes (logistics_locations / logistics_positions) -- routes/
// locations.py's `_serialize_locations` nests `positions` onto each
// location for the list response. The first GET for a company with no
// locations yet seeds the three default yards + bays.
export interface LogisticsPosition {
  id: number
  location_id: number
  code: string
  company_id: number
  is_active: boolean
  created_at: string
}

export interface LogisticsLocation {
  id: number
  name: string
  code: string
  company_id: number
  is_active: boolean
  created_at: string
  positions: LogisticsPosition[]
}

export interface LocationPayload {
  name?: string
  code?: string
  is_active?: boolean
}

// ── Setări → Utilizatori (read-only) ────────────────────────────────────
// Mirrors jarvis/logistics/repositories/user_repository.py::
// LogisticsUserRepository.list_by_company's row shape (GET /api/logistics/
// users, see jarvis/logistics/routes/users.py) -- never carries
// password_hash; logistics never mutates the shared `users` table.
export interface LogisticsUserRow {
  id: number
  name: string
  email: string
  phone: string | null
  is_active: boolean
  role: string | null
}

// ── Parc role-groups (D6) — drive notifications + who may close which step ──
export const PARC_GROUPS = ['Dispo', 'Logistică', 'Vânzări', 'Service'] as const
export type ParcGroup = typeof PARC_GROUPS[number]
export interface GroupMember { id: number; user_id: number; name: string | null; email: string | null }

// ── Configurable Dispo statuses (Task 5c, D1) — the status catalog
// jarvis-alpha publishes + the status->role map an admin maintains. NO Dispo
// status string is hardcoded; the four roles are the fixed vocabulary
// (`livrat_client` added in Phase 2 for the Predat → Livrat client outbound).
export const DISPO_ROLES = ['intrare_flux', 'stoc_curtici', 'livrat_dealer', 'livrat_client'] as const
export type DispoRole = typeof DISPO_ROLES[number]
export interface DispoStatusConfig {
  catalog: string[]
  status_map: Record<DispoRole, string[]>
  missing_in_dispo: string[]
}

// ── Setări → Checklisturi (one checklist per destinație) ────────────────
// Mirrors jarvis/logistics/repositories/checklist_repository.py's row
// shape (logistics_checklists) -- `destinatie` is the fixed 4-value enum
// per the design spec, `items` an ordered list of {label, done}. The
// first GET for a company with no checklists yet seeds the four
// destinație defaults.
export type ChecklistDestinatie = 'Intern' | 'AAP' | 'Export' | 'Expunere'

export interface ChecklistItem {
  label: string
  done: boolean
}

export interface LogisticsChecklist {
  id: number
  company_id: number
  destinatie: ChecklistDestinatie
  items: ChecklistItem[]
  created_at: string
  updated_at: string
}

// ── Setări → Îngrijire (care programs CRUD) ─────────────────────────────
// Mirrors jarvis/logistics/repositories/care_program_repository.py's row
// shape (logistics_care_programs). The first GET for a company with no
// programs yet seeds the two defaults (Verificare baterie 12 V /
// Verificare încărcare tracțiune, both `approval_state: 'Așteaptă
// aprobare'`).
export interface CareProgram {
  id: number
  company_id: number
  name: string
  interval_days: number | null
  unit: string | null
  requires_measured_result: boolean
  approval_state: string
  is_active: boolean
  created_at: string
}

export interface CareProgramPayload {
  name?: string
  interval_days?: number
  unit?: string
  requires_measured_result?: boolean
  approval_state?: string
  is_active?: boolean
}

// ── Setări → Sincronizare (intake event log + "Simulează" demo) ─────────
// Mirrors jarvis/logistics/repositories/intake_event_repository.py's row
// shape (logistics_intake_events) -- the Setări → Sincronizare panel's
// "Jurnal de actualizări" log. `GET /api/logistics/intake/events` and
// `POST /api/logistics/intake/simulate` (jarvis/logistics/routes/
// intake.py) are the browser-facing, `@login_required` pair added for
// this panel -- NOT the shared-secret jarvis-alpha feed surface the rest
// of that module exposes (`POST /api/logistics/intake/events` and
// `GET /api/logistics/intake/mapping` stay server-to-server-only, so the
// Sincronizare card only ever displays their paths as text, never calls
// them from the browser).
export interface IntakeEvent {
  id: number
  order_ref: string
  code: string
  payload: Record<string, unknown>
  event_ts: number
  received_at: string
  result: string | null
  company_id: number | null
}

export interface SimulateIntakeResult {
  result: Record<string, unknown>
  event: Record<string, unknown>
}

// ── Fișa mașinii (vehicle detail) ──
// The detail endpoint returns the RAW logistics_vehicles row (order_ref/model/
// plate…, not ParcVehicleRow's projected comanda/vehicul names) + resolved
// location_name/position_code, plus history/tasks/checklist/îngrijire and a
// read-only CarPark `carpark` section matched by VIN.

export interface FisaVehicle {
  id: number
  order_ref: string
  vin: string | null
  model: string | null
  plate: string | null
  destinatie: string | null
  etapa_parc: string
  predare: string
  eta: string | null
  arrived_at: string | null
  location_id: number | null
  position_id: number | null
  location_name: string | null
  position_code: string | null
  company_id: number | null
  /** Human-confirmed reception fields (keys/condition/bay…) — drives the
   * "Custodie și predare" card. */
  confirmed_fields?: Record<string, unknown> | null
  updated_at?: string | null
  /** per-car ticked destination-checklist item labels. */
  checklist_done?: string[]
}

export interface FisaHistoryRow {
  id: number
  event_type: string
  old_value: unknown
  new_value: unknown
  actor: string | null
  created_at: string
}

export interface FisaTask {
  id: number
  action: string | null
  type: string
  status: string
  assignee: string | null
  due_at: string | null
  /** null = one-time; N = recurring every N days (Activități → Recurente). */
  recurrence_days: number | null
  /** last logged measurement for a recurrent/îngrijire task, if any. */
  measured_result?: Record<string, unknown> | null
}

export interface FisaChecklist {
  destinatie: string
  items: unknown[]
}

export interface FisaCostLine {
  id: number
  cost_type: string
  description: string | null
  currency: string | null
  planned_amount: number | null
  spent_amount?: number | null
}

export interface FisaDocument {
  id: number
  document_type: string
  title: string | null
  file_url: string | null
  mime_type: string | null
}

export interface FisaCarpark {
  matched: boolean
  vin: string | null
  carpark_vehicle_id?: number
  costs: FisaCostLine[]
  documents: FisaDocument[]
}

/** A logistics-own cost line (editable), vs the read-only CarPark FisaCostLine. */
export interface LogisticsCost {
  id: number
  cost_type: string
  description: string | null
  amount: number | null
  currency: string | null
  incurred_on: string | null
  created_at: string
}

/** A logistics-own document (editable), file_url presigned for display. */
export interface LogisticsDocument {
  id: number
  document_type: string
  title: string | null
  file_url: string | null
  mime_type: string | null
  expires_on: string | null
  created_at: string
}

/** A logistics-own gallery photo; `url` presigned for display. */
export interface LogisticsPhoto {
  id: number
  url: string | null
  caption: string | null
  is_cover: boolean
  created_at: string
}

/** A structured damage record; `photo_url` presigned when present. */
export interface LogisticsDamage {
  id: number
  zone: string | null
  description: string | null
  severity: string | null
  photo_url: string | null
  created_at: string
}

export interface VehicleDetail {
  vehicle: FisaVehicle
  history: FisaHistoryRow[]
  tasks: FisaTask[]
  care: FisaTask[]
  checklist: FisaChecklist | null
  /** per-car checklist readiness derived against the destination template. */
  checklist_done: string[]
  checklist_total: number
  checklist_remaining: number
  checklist_complete: boolean
  carpark: FisaCarpark
  logistics_costs: LogisticsCost[]
  logistics_documents: LogisticsDocument[]
  logistics_photos: LogisticsPhoto[]
  logistics_damages: LogisticsDamage[]
  /** true only when the car is the caller's own company — drives whether the
   * add/upload affordances show (cross-company views are read-only). */
  can_write: boolean
}

export type CareTaskMode = 'done' | 'schedule'

export interface AddCostPayload {
  cost_type: string
  amount?: number
  currency?: string
  description?: string
  incurred_on?: string
}

// ── Yard reception lookup (Task 10) ─────────────────────────────────────
// GET /api/logistics/reception/lookup?vin= → one of four outcomes (own
// company). See jarvis/logistics/routes/reception.py.
export type ReceptionMatch = 'tranzit' | 'parc' | 'curtici' | 'none'

export interface ReceptionLookupVehicle {
  id: number
  order_ref: string
  vin: string | null
  model: string | null
  destinatie: string | null
  etapa_parc: string
  association_status: string
}

export interface ReceptionLookupTask {
  id: number
  action: string
  type: string
  status: string
  assignee: string | null
  due_at: string | null
  flow_step: string | null
}

export interface ReceptionLookupDispo {
  vin: string
  order_ref: string | null
  model: string | null
  dispo_status: string | null
  sales_advisor_name: string | null
}

export interface ReceptionLookupResult {
  match: ReceptionMatch
  vehicle?: ReceptionLookupVehicle
  task?: ReceptionLookupTask | null
  dispo?: ReceptionLookupDispo
}

// ── Flux 01 delivery surface (Task 7-9/11) ──────────────────────────────
export interface DeliveryRequest {
  id: number
  vehicle_id: number
  delivery_date: string | null
  short_notice: boolean
  provisional: boolean
  status: string
  warranty_start_date: string | null
  fiscal_cert_document_id: number | null
  insurance_document_id: number | null
}

export interface DeliveryAccessory {
  id: number
  name: string
  status: 'Comandat' | 'Accesoriu nepregătit' | 'În mașină'
  eta: string | null
}

/** One readiness blocker (jarvis/logistics/services/readiness.py). */
export interface ReadinessBlocker {
  kind: 'reparatie' | 'tehnic' | 'cosmetica' | 'numere' | 'accesoriu' | 'fara_solicitare'
  label: string
  owner: string
  eta: string | null
  since: string | null
}

export interface DeliveryDetail {
  request: DeliveryRequest | null
  ready: boolean
  blockers: ReadinessBlocker[]
  accessories: DeliveryAccessory[]
  /** Whether the caller is in the Dispo group — gates the warranty editor (R12). */
  is_dispo: boolean
}

// ── Stage board (GET /api/logistics/stages) — Phase 2 ───────────────────
// A READ-ONLY reflection of the Flux-01 engine: the six process-stage columns
// (derived server-side from existing state), each with its cars + chips.
// Mirrors jarvis/logistics/services/stages.py (STAGE_COLUMNS keys/labels).
export type StageKey =
  | 'in_tranzit'
  | 'receptionat'
  | 'dauna'
  | 'in_pregatire'
  | 'pregatit'
  | 'predat'

export type StageChipTone = 'neutral' | 'warn' | 'danger'

export interface StageChip {
  label: string
  tone: StageChipTone
  /** ISO timestamp shown beside the label (reception ETA / blocker ETA). */
  eta?: string | null
}

export interface StageCard {
  id: number
  model: string | null
  order_ref: string
  vin: string | null
  stage: StageKey
  /** The owning role (from the open blocker's owner, or the stage default). */
  owner: string | null
  chips: StageChip[]
}

export interface StageColumn {
  key: StageKey
  label: string
  cars: StageCard[]
}

export interface StagesResponse {
  columns: StageColumn[]
}

export const logisticsApi = {
  // `scope` is the tenant switcher: a company id, 'all' (Toate Companiile),
  // or omitted/null -> the backend falls back to current_user's own company
  // (see jarvis/logistics/routes/vehicles.py::_company_filters).
  listVehicles: (filters: ListVehiclesFilters = {}, scope?: LogisticsCompanyScope) => {
    const params: Record<string, string> = {}
    if (filters.q) params.q = filters.q
    if (filters.location_id != null) params.location_id = String(filters.location_id)
    if (filters.destinatie) params.destinatie = filters.destinatie
    if (filters.etapa) params.etapa = filters.etapa
    if (filters.predare) params.predare = filters.predare
    if (filters.sort) params.sort = filters.sort
    if (filters.dir) params.dir = filters.dir
    if (filters.blocked) params.blocked = '1'
    return api.get<{ vehicles: ParcVehicleRow[] }>('/api/logistics/vehicles', withScope(params, scope))
  },

  // Same tenant-scope note as listVehicles -- see
  // jarvis/logistics/routes/tasks.py::get_board / _company_filters.
  getBoard: (filters: GetBoardFilters = {}, scope?: LogisticsCompanyScope) => {
    const params: Record<string, string> = {}
    if (filters.q) params.q = filters.q
    if (filters.location_id != null) params.location_id = String(filters.location_id)
    if (filters.assignee) params.assignee = filters.assignee
    return api.get<{ board: KanbanBoardDict }>('/api/logistics/board', withScope(params, scope))
  },

  // See jarvis/logistics/routes/tasks.py::move_task_route -- `ctx` is sent
  // as-is in the body alongside `to_status`; the backend ignores `block`
  // for any to_status other than 'Blocat'.
  moveTask: (id: number, to_status: KanbanBoardStatus, ctx: MoveTaskContext = {}) =>
    api.post<{ task: MovedTask }>(`/api/logistics/tasks/${id}/move`, { to_status, ...ctx }),

  // See jarvis/logistics/routes/dashboard.py -- same tenant-scope note as
  // listVehicles/getBoard above.
  getToday: (scope?: LogisticsCompanyScope) =>
    api.get<DashboardSnapshot>('/api/logistics/today', withScope({}, scope)),

  // See jarvis/logistics/routes/calendar.py -- `from`/`to` are optional;
  // omitting either lets the backend default to the current week. Same
  // tenant-scope note as listVehicles/getBoard above.
  getCalendar: (range: Partial<GetCalendarRange> = {}, scope?: LogisticsCompanyScope) => {
    const params: Record<string, string> = {}
    if (range.from) params.from = range.from
    if (range.to) params.to = range.to
    return api.get<{ appointments: CalendarAppointment[] }>('/api/logistics/calendar', withScope(params, scope))
  },

  // Companies for the Parc tenant switcher — scoped to the caller's own +
  // org-responsable companies (Admin: all). See
  // jarvis/logistics/routes/vehicles.py::list_companies.
  getCompanies: () => api.get<{ companies: LogisticsCompany[] }>('/api/logistics/companies'),

  // Fișa mașinii — one vehicle's full detail. See
  // jarvis/logistics/routes/vehicles.py::get_vehicle_detail (company-scoped;
  // 403/404). The caller resolves tenant scope server-side from the vehicle's
  // own company, so no scope param here.
  getVehicleDetail: (id: number) =>
    api.get<VehicleDetail>(`/api/logistics/vehicles/${id}`),

  // Fișa → Îngrijire "Adaugă îngrijire": log a done measurement (Finalizat +
  // measured_result) or schedule a future care to-do (De făcut + due_at).
  createCareTask: (
    vehicleId: number,
    opts: { action: string; mode: CareTaskMode; measured?: { value: number; unit: string }; dueAt?: string; assignee?: string },
  ) =>
    api.post<{ task: unknown }>('/api/logistics/tasks', {
      vehicle_id: vehicleId,
      action: opts.action,
      type: 'Îngrijire',
      assignee: opts.assignee,
      ...(opts.mode === 'done'
        ? { status: 'Finalizat', measured_result: opts.measured }
        : { status: 'De făcut', due_at: opts.dueAt }),
    }),

  // Fișa → Costuri (logistics-own).
  addCost: (vehicleId: number, payload: AddCostPayload) =>
    api.post<{ cost: LogisticsCost }>(`/api/logistics/vehicles/${vehicleId}/costs`, payload),
  deleteCost: (costId: number) =>
    api.delete<{ deleted: number }>(`/api/logistics/costs/${costId}`),

  // Fișa → Documente (logistics-own). `form` carries document_type, title and
  // either a `file` part (→ Spaces) or a `file_url` (external link).
  uploadDocument: (vehicleId: number, form: FormData) =>
    api.post<{ document: LogisticsDocument }>(`/api/logistics/vehicles/${vehicleId}/documents`, form),
  deleteDocument: (docId: number) =>
    api.delete<{ deleted: number }>(`/api/logistics/documents/${docId}`),

  // Fișă → Poze & Daune (logistics-own). Photos + damages carry an optional
  // file, so both go through FormData.
  uploadPhoto: (vehicleId: number, form: FormData) =>
    api.post<{ photo: LogisticsPhoto }>(`/api/logistics/vehicles/${vehicleId}/photos`, form),
  deletePhoto: (photoId: number) =>
    api.delete<{ deleted: number }>(`/api/logistics/photos/${photoId}`),
  setCoverPhoto: (photoId: number) =>
    api.post<{ cover: number }>(`/api/logistics/photos/${photoId}/cover`, {}),
  addDamage: (vehicleId: number, form: FormData) =>
    api.post<{ damage: LogisticsDamage }>(`/api/logistics/vehicles/${vehicleId}/damages`, form),
  deleteDamage: (damageId: number) =>
    api.delete<{ deleted: number }>(`/api/logistics/damages/${damageId}`),

  // See jarvis/logistics/routes/tasks.py::create_task_route -- the backend
  // 403s if vehicle_id doesn't belong to the caller's own company.
  createTask: (payload: CreateTaskPayload) =>
    api.post<{ task: CreatedTask }>('/api/logistics/tasks', payload),

  // Complete a task (Activități → "Efectuat"); for a recurrent task the backend
  // also rolls the next occurrence. See tasks.py::complete_task_route (403/404).
  completeTask: (taskId: number, body?: { measured_result?: Record<string, unknown> }) =>
    api.post<{ completed: CreatedTask; next: CreatedTask | null }>(
      `/api/logistics/tasks/${taskId}/complete`, body ?? {}),

  // Tick/untick a destination-checklist item for a car. Own-company only.
  setChecklistItem: (vehicleId: number, label: string, done: boolean) =>
    api.post<{ ok: boolean }>(`/api/logistics/vehicles/${vehicleId}/checklist`, { label, done }),

  // See jarvis/logistics/routes/rules.py -- company-scoped (current_user),
  // same note as listVehicles/getBoard above.
  listRules: () => api.get<{ rules: MappingRule[] }>('/api/logistics/rules'),
  createRule: (payload: MappingRulePayload) =>
    api.post<{ rule: MappingRule }>('/api/logistics/rules', payload),
  updateRule: (id: number, payload: MappingRulePayload) =>
    api.put<{ rule: MappingRule }>(`/api/logistics/rules/${id}`, payload),
  deleteRule: (id: number) =>
    api.delete<{ result: string }>(`/api/logistics/rules/${id}`),

  // See jarvis/logistics/routes/locations.py -- company-scoped.
  listLocations: () => api.get<{ locations: LogisticsLocation[] }>('/api/logistics/locations'),
  createLocation: (payload: LocationPayload) =>
    api.post<{ location: LogisticsLocation }>('/api/logistics/locations', payload),
  updateLocation: (id: number, payload: LocationPayload) =>
    api.put<{ location: LogisticsLocation }>(`/api/logistics/locations/${id}`, payload),
  deleteLocation: (id: number) =>
    api.delete<{ result: string }>(`/api/logistics/locations/${id}`),
  createPosition: (locationId: number, code: string) =>
    api.post<{ position: LogisticsPosition }>(`/api/logistics/locations/${locationId}/positions`, { code }),
  deletePosition: (locationId: number, positionId: number) =>
    api.delete<{ result: string }>(`/api/logistics/locations/${locationId}/positions`, { position_id: positionId }),

  // See jarvis/logistics/routes/users.py -- read-only, company-scoped.
  listUsers: () => api.get<{ users: LogisticsUserRow[] }>('/api/logistics/users'),

  // Parc role-group membership (D6). See jarvis/logistics/routes/users.py.
  getGroupMembers: (group: ParcGroup) =>
    api.get<{ members: GroupMember[] }>(`/api/logistics/groups/${encodeURIComponent(group)}/members`),
  setGroupMembers: (group: ParcGroup, user_ids: number[]) =>
    api.put<{ members: GroupMember[] }>(`/api/logistics/groups/${encodeURIComponent(group)}/members`, { user_ids }),

  // Configurable Dispo statuses (Task 5c, D1). See
  // jarvis/logistics/routes/dispo_statuses.py -- company-scoped via
  // current_user. The catalog itself is published by jarvis-alpha through the
  // shared-secret PUT /intake/statuses (not reachable from the browser).
  getDispoStatuses: () => api.get<DispoStatusConfig>('/api/logistics/dispo-statuses'),
  setDispoStatusMap: (role: DispoRole, statuses: string[]) =>
    api.put<DispoStatusConfig>('/api/logistics/dispo-statuses/map', { role, statuses }),

  // See jarvis/logistics/routes/checklists.py -- company-scoped. `PUT` is
  // an idempotent upsert (full items[] replace, keyed on destinatie).
  listChecklists: () => api.get<{ checklists: LogisticsChecklist[] }>('/api/logistics/checklists'),
  updateChecklist: (destinatie: ChecklistDestinatie, items: ChecklistItem[]) =>
    api.put<{ checklist: LogisticsChecklist }>(`/api/logistics/checklists/${destinatie}`, { items }),

  // See jarvis/logistics/routes/care_programs.py -- company-scoped.
  listCarePrograms: () => api.get<{ care_programs: CareProgram[] }>('/api/logistics/care-programs'),
  createCareProgram: (payload: CareProgramPayload) =>
    api.post<{ care_program: CareProgram }>('/api/logistics/care-programs', payload),
  updateCareProgram: (id: number, payload: CareProgramPayload) =>
    api.put<{ care_program: CareProgram }>(`/api/logistics/care-programs/${id}`, payload),
  deleteCareProgram: (id: number) =>
    api.delete<{ result: string }>(`/api/logistics/care-programs/${id}`),

  // See jarvis/logistics/routes/intake.py -- the browser-facing
  // (`@login_required`) pair, company-scoped via current_user.
  // `simulateIntakeEvent` drives the "Simulează eveniment Dispo" button
  // through the REAL apply_event() pipeline (not a fake) -- it creates a
  // genuine vehicle + Recepție task and logs a real event row.
  listIntakeEvents: () => api.get<{ events: IntakeEvent[] }>('/api/logistics/intake/events'),
  simulateIntakeEvent: () => api.post<SimulateIntakeResult>('/api/logistics/intake/simulate'),

  // ── Flux 01 delivery surface ──
  getDeliveryDetail: (vehicleId: number) =>
    api.get<DeliveryDetail>(`/api/logistics/vehicles/${vehicleId}/delivery`),
  createDeliveryRequest: (vehicleId: number, body: { delivery_date: string; sales_user_id?: number; accessories?: string[] }) =>
    api.post<{ request: DeliveryRequest; warnings: string[] }>(`/api/logistics/vehicles/${vehicleId}/delivery-request`, body),
  changeDeliveryDate: (vehicleId: number, delivery_date: string, reason?: string) =>
    api.patch<{ request: DeliveryRequest; warnings: string[] }>(`/api/logistics/vehicles/${vehicleId}/delivery-request/date`, { delivery_date, reason }),
  setWarranty: (vehicleId: number, warranty_start_date: string) =>
    api.patch<{ request: DeliveryRequest }>(`/api/logistics/vehicles/${vehicleId}/delivery-request/warranty`, { warranty_start_date }),
  linkDeliveryDocuments: (vehicleId: number, body: { fiscal_cert_document_id?: number; insurance_document_id?: number }) =>
    api.patch<{ request: DeliveryRequest }>(`/api/logistics/vehicles/${vehicleId}/delivery-request/documents`, body),
  addAccessories: (vehicleId: number, names: string[]) =>
    api.post<{ accessories: DeliveryAccessory[] }>(`/api/logistics/vehicles/${vehicleId}/accessories`, { names }),
  setAccessoryStatus: (accessoryId: number, status: string, eta?: string) =>
    api.patch<{ accessory: DeliveryAccessory }>(`/api/logistics/accessories/${accessoryId}`, { status, eta }),
  markReady: (vehicleId: number, position_id: number) =>
    api.post<{ vehicle: FisaVehicle }>(`/api/logistics/vehicles/${vehicleId}/ready`, { position_id }),

  // ── Yard reception lookup (Task 10) ──
  // See jarvis/logistics/routes/reception.py — own-company; the VIN is
  // normalized/uppercased server-side too.
  getReceptionLookup: (vin: string) =>
    api.get<ReceptionLookupResult>('/api/logistics/reception/lookup', { vin }),
  createUnmatchedReception: (vin: string, note?: string) =>
    api.post<{ vehicle: ReceptionLookupVehicle; task: ReceptionLookupTask; created: boolean }>(
      '/api/logistics/reception/unmatched', { vin, note }),

  // ── Stage board (Phase 2) ──
  // The derived 6-column process board. Same tenant-scope note as
  // listVehicles/getBoard. See jarvis/logistics/routes/stages.py.
  getStages: (scope?: LogisticsCompanyScope) =>
    api.get<StagesResponse>('/api/logistics/stages', withScope({}, scope)),

  // Mark a 'Pregătit de predare' car as handed to the client ('Predat') — the
  // Predat terminus; enqueues the 'Livrat client' outbound event. Logistică
  // group only (jarvis/logistics/routes/delivery.py::mark_delivered_route).
  markDelivered: (vehicleId: number) =>
    api.post<{ vehicle: FisaVehicle }>(`/api/logistics/vehicles/${vehicleId}/delivered`, {}),
}
