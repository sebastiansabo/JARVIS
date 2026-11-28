import { api } from './client'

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
  vehicle_model: string | null
  order_ref: string
  location_name: string | null
  position_code: string | null
  assignee: string | null
  due_at: string | null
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
export interface MoveTaskContext {
  block?: { responsible: string; next_action: string }
  reception?: {
    vin: string
    location_id: number
    position_id: number
    keys: number
    condition: string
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

export interface DashboardSnapshot {
  activitati_azi: DashboardTaskCard[]
  masini_in_custodie: number
  programari_azi: number
  blocaje: number
  situatia_parcului: Record<string, number>
  agenda: DashboardTaskCard[]
  activitate_in_lucru: DashboardTaskCard | null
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
}

// Returned task shape is the raw logistics_tasks row (TaskRepository.
// create_task's RETURNING *) -- same note as MovedTask above.
export interface CreatedTask {
  id: number
  [key: string]: unknown
}

export const logisticsApi = {
  // company_id is never sent from the client -- the backend resolves the
  // acting company from current_user (see jarvis/logistics/routes/vehicles.py).
  listVehicles: (filters: ListVehiclesFilters = {}) => {
    const params: Record<string, string> = {}
    if (filters.q) params.q = filters.q
    if (filters.location_id != null) params.location_id = String(filters.location_id)
    if (filters.destinatie) params.destinatie = filters.destinatie
    if (filters.etapa) params.etapa = filters.etapa
    if (filters.predare) params.predare = filters.predare
    if (filters.sort) params.sort = filters.sort
    if (filters.dir) params.dir = filters.dir
    return api.get<{ vehicles: ParcVehicleRow[] }>('/api/logistics/vehicles', params)
  },

  // Same company-scoping note as listVehicles -- see
  // jarvis/logistics/routes/tasks.py::get_board / _user_company_id.
  getBoard: (filters: GetBoardFilters = {}) => {
    const params: Record<string, string> = {}
    if (filters.q) params.q = filters.q
    if (filters.location_id != null) params.location_id = String(filters.location_id)
    if (filters.assignee) params.assignee = filters.assignee
    return api.get<{ board: KanbanBoardDict }>('/api/logistics/board', params)
  },

  // See jarvis/logistics/routes/tasks.py::move_task_route -- `ctx` is sent
  // as-is in the body alongside `to_status`; the backend ignores `block`
  // for any to_status other than 'Blocat'.
  moveTask: (id: number, to_status: KanbanBoardStatus, ctx: MoveTaskContext = {}) =>
    api.post<{ task: MovedTask }>(`/api/logistics/tasks/${id}/move`, { to_status, ...ctx }),

  // See jarvis/logistics/routes/dashboard.py -- company_id is never sent
  // from the client, same note as listVehicles/getBoard above.
  getToday: () => api.get<DashboardSnapshot>('/api/logistics/today'),

  // See jarvis/logistics/routes/calendar.py -- `from`/`to` are optional;
  // omitting either lets the backend default to the current week. Same
  // company-scoping note as listVehicles/getBoard above.
  getCalendar: (range: Partial<GetCalendarRange> = {}) => {
    const params: Record<string, string> = {}
    if (range.from) params.from = range.from
    if (range.to) params.to = range.to
    return api.get<{ appointments: CalendarAppointment[] }>('/api/logistics/calendar', params)
  },

  // See jarvis/logistics/routes/tasks.py::create_task_route -- the backend
  // 403s if vehicle_id doesn't belong to the caller's own company.
  createTask: (payload: CreateTaskPayload) =>
    api.post<{ task: CreatedTask }>('/api/logistics/tasks', payload),
}
