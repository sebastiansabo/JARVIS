"""Vehicle Repository — Data access for logistics_vehicles.

Mirrors carpark/repositories/vehicle_repository.py's style: BaseRepository
for connection handling, a server-field-safe whitelist for create/update, and
Json() wrapping for the JSONB column.
"""
from typing import Any, Dict, List, Optional

from psycopg2.extras import Json

from core.base_repository import BaseRepository
from logistics.repositories._scope import _NO_SCOPE, company_scope_clause

# JSONB columns on logistics_vehicles. psycopg2 cannot adapt a raw Python
# dict into JSONB directly (it raises "can't adapt type 'dict'"), so any
# dict value bound for one of these columns must be wrapped in Json().
VEHICLE_JSONB_FIELDS = {'confirmed_fields', 'reception_checklist'}

# A document within this many days of expiry badges "expiră curând" (vs
# "expirat" once past). Must stay in sync with the daily expiry alert.
_EXPIRY_WARN_DAYS = 30

# Fields a caller may set via create_vehicle()/update_vehicle() (whitelist —
# mirrors carpark's VEHICLE_UPDATABLE_FIELDS pattern). `id`, `created_at`,
# `updated_at` are server-controlled and excluded.
VEHICLE_FIELDS = {
    'order_ref', 'vin', 'model', 'plate', 'destinatie',
    'location_id', 'position_id', 'etapa_parc', 'predare',
    'eta', 'arrived_at', 'confirmed_fields', 'last_event_ts',
    'company_id',
    # Flux 01 additions
    'sales_user_id', 'sales_advisor_name', 'tip_stoc', 'client_name',
    'association_status', 'received_cmr_document_id', 'reception_checklist',
}


def _adapt_jsonb(column: str, value: Any) -> Any:
    """Wrap a dict/list bound for a JSONB column in Json() so psycopg2 can
    adapt it. Strings (already-serialized JSON) and None pass through."""
    if column in VEHICLE_JSONB_FIELDS and isinstance(value, (dict, list)):
        return Json(value)
    return value


# Parc register (Task 6) — whitelist mapping each sortable display column to
# its real SQL expression. Keys are exactly the 8 display columns from the
# design spec (§4.1); `filters['sort']` is looked up here, never interpolated
# raw, so an unknown/absent key can never become a SQL-injection vector or an
# "unknown column" error -- it just falls through to the stable default order.
_VEHICLE_SORT_COLUMNS = {
    'vehicul': 'v.model',
    'comanda': 'v.order_ref',
    'locatie': 'l.name',
    'pozitie': 'p.code',
    'destinatie': 'v.destinatie',
    'etapa_parc': 'v.etapa_parc',
    'predare': 'v.predare',
    'vin': 'v.vin',
}

# Task 12: an open CMR repair blocks delivery. Inlined (mirrors
# DamageRepository.has_open_cmr_repair's literals) so the register row can flag
# it in the one list query — no per-row readiness call. A car is "blocked for
# delivery" when its predare was synced to 'Blocat' (an active request with an
# open readiness blocker) OR a CMR repair is still open (blocks even with no
# request yet). The specific blocker KINDS stay on the Fișă/stage board, which
# reuse readiness.evaluate (Review Focus: readiness computed in one place).
_OPEN_CMR_REPAIR_EXISTS = (
    "EXISTS(SELECT 1 FROM logistics_vehicle_damages d "
    "WHERE d.vehicle_id = v.id AND d.source = 'Daună CMR' AND d.repair_status = 'Deschisă')"
)
_DELIVERY_BLOCKED_SQL = f"(v.predare = 'Blocat' OR {_OPEN_CMR_REPAIR_EXISTS})"


class LogisticsVehicleRepository(BaseRepository):
    """Data access for logistics_vehicles.

    Named `LogisticsVehicleRepository` (not `VehicleRepository`) — the
    modularity hook flags any class name duplicated across modules, and
    carpark already owns a `VehicleRepository`.
    """

    def get_vehicle_by_order_ref(self, order_ref: str, company_id: int = None) -> Optional[Dict[str, Any]]:
        """Lookup a vehicle by its order reference (the intake dedup key).

        order_ref is globally UNIQUE, so company_id is an extra safety filter
        (never a second disambiguating key) — pass None to look up regardless
        of tenant.
        """
        if company_id is not None:
            return self.query_one(
                'SELECT * FROM logistics_vehicles WHERE order_ref = %s AND company_id = %s',
                (order_ref, company_id),
            )
        return self.query_one(
            'SELECT * FROM logistics_vehicles WHERE order_ref = %s',
            (order_ref,),
        )

    def get_vehicle_by_order_ref_or_vin(self, order_ref: str, vin: Optional[str],
                                         company_id: int = None) -> Optional[Dict[str, Any]]:
        """Lookup a vehicle by order_ref (the primary intake dedup key)
        first; if that misses, fall back to a non-null vin match. Lets a
        jarvis-alpha push complete/backfill a vehicle that was seeded under
        a VIN-fallback order_ref -- e.g. import_centralizator.py's
        `order = vin if vin else ...` placeholder, used when a car arrives
        with no real order number yet -- once the real order number shows
        up in a later push for the same VIN. Returns None if neither
        matches.

        Both lookups are scoped by company_id when given (same
        safety-filter convention as get_vehicle_by_order_ref: order_ref is
        globally UNIQUE so company_id is never a disambiguating key, just a
        tenant guard). vin has no UNIQUE constraint (see VEHICLE_FIELDS'
        schema note), so a tie among several vehicles sharing one vin
        resolves to the lowest id for determinism.
        """
        by_order_ref = self.get_vehicle_by_order_ref(order_ref, company_id)
        if by_order_ref is not None:
            return by_order_ref

        if not vin:
            return None

        if company_id is not None:
            return self.query_one(
                'SELECT * FROM logistics_vehicles WHERE vin = %s AND company_id = %s '
                'ORDER BY id ASC LIMIT 1',
                (vin, company_id),
            )
        return self.query_one(
            'SELECT * FROM logistics_vehicles WHERE vin = %s ORDER BY id ASC LIMIT 1',
            (vin,),
        )

    def get_vehicle_by_id(self, vehicle_id: int) -> Optional[Dict[str, Any]]:
        """Full vehicle record by id."""
        return self.query_one('SELECT * FROM logistics_vehicles WHERE id = %s', (vehicle_id,))

    def set_checklist_item(self, vehicle_id: int, company_id: int, label: str, done: bool) -> int:
        """Tick/untick one destination-checklist item for this car (own-company).

        Stores the set of ticked labels in `checklist_done`; an unknown label is
        tolerated (just added/removed). Returns rows affected (0 = not found /
        not the caller's car)."""
        row = self.query_one(
            'SELECT checklist_done FROM logistics_vehicles WHERE id = %s AND company_id = %s',
            (vehicle_id, company_id))
        if row is None:
            return 0
        current = row.get('checklist_done') or []
        labels = {str(x) for x in current}
        if done:
            labels.add(label)
        else:
            labels.discard(label)
        return self.execute(
            'UPDATE logistics_vehicles SET checklist_done = %s, updated_at = CURRENT_TIMESTAMP '
            'WHERE id = %s AND company_id = %s',
            (Json(sorted(labels)), vehicle_id, company_id), returning=False)

    def get_vehicle_by_vin(self, vin: str, company_id: int) -> Optional[Dict[str, Any]]:
        """The vehicle for a VIN within a company (the yard reception lookup,
        Task 3) — always company-scoped so a VIN is never resolved across
        tenants. vin has no UNIQUE constraint, so a tie resolves to the lowest
        id for determinism. Returns None if no match."""
        if not vin:
            return None
        return self.query_one(
            'SELECT * FROM logistics_vehicles WHERE vin = %s AND company_id = %s '
            'ORDER BY id ASC LIMIT 1',
            (vin, company_id),
        )

    def create_vehicle(self, data: Dict[str, Any], cursor=None) -> Dict[str, Any]:
        """Insert a new vehicle. Returns the created record.

        Raises psycopg2.errors.UniqueViolation (via the DB) if order_ref
        already exists — callers rely on that for the intake pipeline's
        idempotent-create behaviour (Task 2).

        `cursor` (optional): run on an already-open shared cursor inside an
        execute_many() transaction instead of auto-committing — lets the
        intake create-vehicle-plus-reception-task path (rules.py) write the
        vehicle, task, and history rows atomically.
        """
        safe_data = {k: v for k, v in data.items() if k in VEHICLE_FIELDS}
        if not safe_data.get('order_ref'):
            raise ValueError('order_ref is required')

        columns = list(safe_data.keys())
        placeholders = ', '.join(['%s'] * len(columns))
        col_names = ', '.join(columns)
        values = [_adapt_jsonb(c, safe_data[c]) for c in columns]

        sql = f'INSERT INTO logistics_vehicles ({col_names}) VALUES ({placeholders}) RETURNING *'
        if cursor is not None:
            return self._execute_on_cursor(cursor, sql, tuple(values), returning=True)
        return self.execute(sql, tuple(values), returning=True)

    def update_vehicle(self, vehicle_id: int, patch: Dict[str, Any], cursor=None,
                       allow_ready_predare: bool = False) -> Optional[Dict[str, Any]]:
        """Update vehicle fields. Returns the updated record (or the
        unchanged current record if patch has no whitelisted fields).

        `cursor` (optional): run on an already-open shared cursor inside an
        execute_many() transaction instead of auto-committing — lets the
        reception-confirm move (moves.py) write the vehicle, task status, and
        history rows atomically.

        `allow_ready_predare` (Task 9, R17): `predare = 'Pregătit de predare'`
        may ONLY be set through readiness.mark_ready (which re-evaluates every
        blocker first). Any other writer trying to set it is a bug — reject it
        here so the ready status can never be forged by a plain update.
        """
        if patch.get('predare') == 'Pregătit de predare' and not allow_ready_predare:
            raise ValueError(
                "predare 'Pregătit de predare' may only be set via readiness.mark_ready"
            )
        safe_data = {k: v for k, v in patch.items() if k in VEHICLE_FIELDS}
        if not safe_data:
            return self.get_vehicle_by_id(vehicle_id)

        sets = []
        params = []
        for key, value in safe_data.items():
            sets.append(f'{key} = %s')
            params.append(_adapt_jsonb(key, value))
        sets.append('updated_at = CURRENT_TIMESTAMP')

        params.append(vehicle_id)
        sql = f"UPDATE logistics_vehicles SET {', '.join(sets)} WHERE id = %s RETURNING *"
        if cursor is not None:
            return self._execute_on_cursor(cursor, sql, tuple(params), returning=True)
        return self.execute(sql, tuple(params), returning=True)

    def list_vehicles(self, filters: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Parc register — the flat vehicle list behind GET /api/logistics/vehicles.

        `filters` (all optional except `company_id`):
          q            — free-text search against VIN / order_ref / model / plate
                         (NULL vin is treated as empty via COALESCE, so a
                         not-yet-received car with no VIN still matches on
                         order_ref/model without the query erroring).
          location_id  — exact match on logistics_vehicles.location_id
          destinatie   — exact match (`Intern`/`AAP`/`Export`/`Expunere`)
          etapa        — exact match on etapa_parc
          predare      — exact match on predare
          sort         — one of the 8 display columns (see
                         `_VEHICLE_SORT_COLUMNS`); unknown/absent -> default order
          dir          — 'asc' (default) or 'desc'; anything else -> 'asc'
          company_id   — single-company tenant scope
          company_ids  — multi-company 'Toate Companiile' scope (None=every
                         company for Admin, []=nothing, [ids]=IN); when present
                         it supersedes company_id (see company_scope_clause)

        Returns rows shaped for the Parc table: the 8 display columns
        (vehicul, comanda, locatie, pozitie, destinatie, etapa_parc, predare,
        vin) plus id/location_id/position_id for the row-click -> detail nav.

        Order is always stable: an explicit `sort` is tie-broken by `v.id`,
        and with no (or an unrecognized) `sort` the whole result falls back
        to `v.id ASC` (insertion order) -- never "whatever Postgres felt like
        today" for two rows with equal sort keys.
        """
        scope_clause, scope_params = company_scope_clause(
            'v.company_id', filters.get('company_id'),
            filters.get('company_ids', _NO_SCOPE),
        )
        where = [scope_clause]
        params: list = list(scope_params)

        q = filters.get('q')
        if q:
            like = f'%{q}%'
            where.append(
                "(COALESCE(v.vin, '') ILIKE %s OR v.order_ref ILIKE %s "
                "OR COALESCE(v.model, '') ILIKE %s OR COALESCE(v.plate, '') ILIKE %s)"
            )
            params.extend([like, like, like, like])

        location_id = filters.get('location_id')
        if location_id is not None:
            where.append('v.location_id = %s')
            params.append(location_id)

        destinatie = filters.get('destinatie')
        if destinatie:
            where.append('v.destinatie = %s')
            params.append(destinatie)

        etapa = filters.get('etapa')
        if etapa:
            where.append('v.etapa_parc = %s')
            params.append(etapa)

        predare = filters.get('predare')
        if predare:
            where.append('v.predare = %s')
            params.append(predare)

        # Task 12: "Cu blocaje de livrare" filter — only cars blocked for delivery.
        if filters.get('blocked'):
            where.append(_DELIVERY_BLOCKED_SQL)

        sort_col = _VEHICLE_SORT_COLUMNS.get(filters.get('sort'))
        if sort_col is None:
            order_clause = 'v.id ASC'
        else:
            direction = 'DESC' if str(filters.get('dir', 'asc')).lower() == 'desc' else 'ASC'
            order_clause = f'{sort_col} {direction}, v.id ASC'

        sql = f'''
            SELECT
                v.id, v.model AS vehicul, v.order_ref AS comanda,
                l.name AS locatie, p.code AS pozitie,
                v.destinatie, v.etapa_parc, v.predare, v.vin,
                v.location_id, v.position_id,
                v.association_status,
                {_OPEN_CMR_REPAIR_EXISTS} AS has_open_cmr_repair,
                {_DELIVERY_BLOCKED_SQL} AS delivery_blocked,
                (SELECT json_build_object('action', t.action, 'due_at', t.due_at)
                   FROM logistics_tasks t
                   WHERE t.vehicle_id = v.id AND t.status <> 'Finalizat'
                     AND t.due_at IS NOT NULL
                   ORDER BY t.due_at ASC LIMIT 1) AS next_task,
                (SELECT CASE
                   WHEN bool_or(d.expires_on < CURRENT_DATE) THEN 'expired'
                   WHEN bool_or(d.expires_on <= CURRENT_DATE + {_EXPIRY_WARN_DAYS}) THEN 'expiring'
                   ELSE 'none' END
                   FROM logistics_vehicle_documents d
                   WHERE d.vehicle_id = v.id AND d.expires_on IS NOT NULL) AS doc_alert,
                -- the single most-urgent document in the alert window, so the
                -- register can name it ("RCA expirat") instead of a generic badge.
                -- ORDER BY expires_on ASC surfaces the most overdue (if any
                -- expired) else the soonest-expiring, matching doc_alert above.
                (SELECT d.document_type
                   FROM logistics_vehicle_documents d
                   WHERE d.vehicle_id = v.id AND d.expires_on IS NOT NULL
                     AND d.expires_on <= CURRENT_DATE + {_EXPIRY_WARN_DAYS}
                   ORDER BY d.expires_on ASC LIMIT 1) AS doc_alert_label,
                -- how many of the car's destination-checklist items are still
                -- unticked (warning-only stage gate). Template items are
                -- strings OR {{label}} dicts; a ticked label that no longer
                -- exists in the template simply doesn't match.
                (SELECT COUNT(*)
                   FROM logistics_checklists lc
                   CROSS JOIN LATERAL jsonb_array_elements(lc.items) AS item
                   WHERE lc.company_id = v.company_id AND lc.destinatie = v.destinatie
                     AND NOT jsonb_exists(v.checklist_done, COALESCE(item->>'label', item#>>'{{}}'))
                ) AS checklist_remaining
            FROM logistics_vehicles v
            LEFT JOIN logistics_locations l ON v.location_id = l.id
            LEFT JOIN logistics_positions p ON v.position_id = p.id
            WHERE {' AND '.join(where)}
            ORDER BY {order_clause}
        '''
        return self.query_all(sql, tuple(params))

    def list_for_stages(self, company_id=None, company_ids=_NO_SCOPE) -> List[Dict[str, Any]]:
        """Raw per-car facts for the derived stage board (Phase 2).

        One row per in-scope vehicle carrying the EXISTING state the board
        derives its resting column from — `etapa_parc`, `predare`,
        `association_status` — plus three computed facts:
          - `has_open_cmr_repair` + `open_repair_claim_status`: whether a CMR
            damage is still open for repair (the Daună column) and that
            repair's claim status (its chip).
          - `active_request_short_notice`: the newest active delivery request's
            `short_notice` flag, or NULL when none is active. `short_notice` is
            NOT NULL DEFAULT FALSE, so a live request never reads NULL here —
            the service takes `has_active_request = (value is not None)`.
          - `reception_task`: the still-open Recepție task (status + eta) for
            the 'În tranzit' column's `Recepție deschisă / Lipsă` chip.

        No new DB columns (board design constraint): everything is derived.
        The stage service (services/stages.py) turns these facts into columns +
        chips. Company-scoped exactly like list_vehicles (company_scope_clause;
        fails closed — a falsy single company_id yields `1=0`, never an
        unscoped read). The Romanian status literals are inlined in SQL, as the
        rest of this repo's SQL already does ('Finalizat' in list_vehicles,
        'Recepție' in task_repository); the Python-side enums stay the source
        for logic.
        """
        scope_clause, scope_params = company_scope_clause(
            'v.company_id', company_id, company_ids,
        )
        sql = f'''
            SELECT
                v.id, v.model AS vehicul, v.order_ref, v.vin, v.destinatie, v.company_id,
                v.etapa_parc, v.predare, v.association_status,
                EXISTS(SELECT 1 FROM logistics_vehicle_damages d
                         WHERE d.vehicle_id = v.id AND d.source = 'Daună CMR'
                           AND d.repair_status = 'Deschisă') AS has_open_cmr_repair,
                (SELECT d.claim_status FROM logistics_vehicle_damages d
                   WHERE d.vehicle_id = v.id AND d.source = 'Daună CMR'
                     AND d.repair_status = 'Deschisă'
                   ORDER BY d.id ASC LIMIT 1) AS open_repair_claim_status,
                (SELECT dr.short_notice FROM logistics_delivery_requests dr
                   WHERE dr.vehicle_id = v.id AND dr.status IN ('Solicitată', 'Reprogramată')
                   ORDER BY dr.id DESC LIMIT 1) AS active_request_short_notice,
                (SELECT json_build_object('status', t.status, 'eta', t.eta, 'due_at', t.due_at)
                   FROM logistics_tasks t
                   WHERE t.vehicle_id = v.id AND t.type = 'Recepție' AND t.status <> 'Finalizat'
                   ORDER BY t.created_at ASC LIMIT 1) AS reception_task
            FROM logistics_vehicles v
            WHERE {scope_clause}
            ORDER BY v.id ASC
        '''
        return self.query_all(sql, tuple(scope_params))

    def list_companies(self, company_ids=None) -> List[Dict[str, Any]]:
        """Companies for the Parc 'Toate Companiile' tenant switcher.

        Scoped identically to _all_companies_scope() so the dropdown never
        offers (nor the 'all' aggregate exposes) a company the caller may not
        view: company_ids=None -> every company (Admin); [] -> none; [ids] ->
        those. Returns [{id, name}] (name = companies.company).
        """
        if company_ids is None:
            return self.query_all('SELECT id, company AS name FROM companies ORDER BY company')
        if not company_ids:
            return []
        return self.query_all(
            'SELECT id, company AS name FROM companies WHERE id = ANY(%s) ORDER BY company',
            (list(company_ids),),
        )
