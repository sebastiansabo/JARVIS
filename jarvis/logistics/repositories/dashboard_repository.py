"""Dashboard Repository — Data access for the Azi (today) landing-page
aggregate (§4.3 of docs/superpowers/specs/2026-11-27-jarvis-parc-design.md).

Mirrors TaskRepository.get_board()'s join style (tasks -> vehicles ->
locations/positions) and BaseRepository usage. A handful of fixed queries
per call (never per-row) — no N+1.
"""
from datetime import date, timedelta
from typing import Any, Dict, Optional

from core.base_repository import BaseRepository
from logistics.repositories._scope import _NO_SCOPE, company_scope_clause

# Task type that represents a scheduled appointment (the "Programări azi"
# stat card).
_PROGRAMARE = 'Programare'
_BLOCAT = 'Blocat'
_IN_LUCRU = 'În lucru'

# Flux 01 Azi counts (Task 12).
_PREDARE_DELIVERED = 'Predat'
_ASSOCIATION_CLARIFICARE = 'În clarificare'
_DAMAGE_SOURCE_CMR = 'Daună CMR'
_REPAIR_OPEN = 'Deschisă'
_REQUEST_ACTIVE = ('Solicitată', 'Reprogramată')
# A near-term delivery horizon: today + this many days (R11 "2 days before").
_DELIVERY_HORIZON_DAYS = 2

# Card shape shared by activitati_azi/agenda and activitate_in_lucru —
# mirrors TaskRepository.get_board()'s 9-key card, plus `status` (the Azi
# dashboard mixes multiple statuses into one list, unlike the board's
# per-column grouping, so status must travel with each card).
_TASK_CARD_SELECT = '''
    SELECT
        t.id, t.action AS title, t.type, t.status,
        v.model AS vehicle_model, v.order_ref,
        l.name AS location_name, p.code AS position_code,
        t.assignee, t.due_at
    FROM logistics_tasks t
    JOIN logistics_vehicles v ON t.vehicle_id = v.id
    LEFT JOIN logistics_locations l ON v.location_id = l.id
    LEFT JOIN logistics_positions p ON v.position_id = p.id
'''


class DashboardRepository(BaseRepository):
    """Data access for the Azi (today) landing-dashboard aggregate."""

    def today(self, company_id: int, today_date: date, company_ids=_NO_SCOPE) -> Dict[str, Any]:
        """One snapshot of "today" for the Azi dashboard.

        Returns a dict with:
          activitati_azi     — today's tasks (due_at::date == today_date),
                                joined to vehicle model/order_ref
          masini_in_custodie — count of vehicles for the company
          programari_azi     — count of today's `Programare`-type tasks
          blocaje            — count of DISTINCT vehicles with at least one
                                `Blocat` task for the company (not
                                date-scoped — a blockage doesn't stop
                                mattering at midnight). "Mașini cu blocaje"
                                is a vehicle count, not a task count — a
                                vehicle blocked by two separate tasks must
                                still only count once.
          situatia_parcului  — {etapa_parc: count} over the company's vehicles
          agenda              — same list as activitati_azi, ordered by due_at
          activitate_in_lucru — the first `În lucru` task (oldest first,
                                 mirrors get_open_reception_task's ordering),
                                 or None if there isn't one

        Everything is scoped to `company_id`. The today-filter runs in SQL
        (`t.due_at::date = %s`) — dict_from_row serializes due_at to an ISO
        string, which can't be date-compared correctly in Python.
        """
        # One scope resolution, reused across every sub-query — aliased
        # (`t.company_id`) for the task-card joins, bare (`company_id`) for
        # the single-table vehicle/task counts. Supports the 'Toate
        # Companiile' view (company_ids) exactly like the register/board.
        t_clause, t_params = company_scope_clause('t.company_id', company_id, company_ids)
        c_clause, c_params = company_scope_clause('company_id', company_id, company_ids)

        today_tasks = self.query_all(
            f'''{_TASK_CARD_SELECT}
            WHERE {t_clause} AND t.due_at::date = %s
            ORDER BY t.due_at ASC, t.id ASC
            ''',
            (*t_params, today_date),
        )

        programari_azi = sum(1 for task in today_tasks if task['type'] == _PROGRAMARE)

        masini_row = self.query_one(
            f'SELECT COUNT(*) AS cnt FROM logistics_vehicles WHERE {c_clause}',
            tuple(c_params),
        )
        masini_in_custodie = masini_row['cnt'] if masini_row else 0

        # "Mașini cu blocaje" (vehicles with blockages) — COUNT(DISTINCT
        # vehicle_id), not COUNT(*): a vehicle with two Blocat tasks must
        # still count as one blocked car, not two.
        blocaje_row = self.query_one(
            f'SELECT COUNT(DISTINCT vehicle_id) AS cnt FROM logistics_tasks WHERE {c_clause} AND status = %s',
            (*c_params, _BLOCAT),
        )
        blocaje = blocaje_row['cnt'] if blocaje_row else 0

        etapa_rows = self.query_all(
            f'''
            SELECT etapa_parc, COUNT(*) AS cnt
            FROM logistics_vehicles
            WHERE {c_clause}
            GROUP BY etapa_parc
            ''',
            tuple(c_params),
        )
        situatia_parcului = {row['etapa_parc']: row['cnt'] for row in etapa_rows}

        activitate_in_lucru: Optional[Dict[str, Any]] = self.query_one(
            f'''{_TASK_CARD_SELECT}
            WHERE {t_clause} AND t.status = %s
            ORDER BY t.created_at ASC, t.id ASC
            LIMIT 1
            ''',
            (*t_params, _IN_LUCRU),
        )

        flux = self._flux_counts(company_id, today_date, company_ids)

        return {
            'activitati_azi': today_tasks,
            'masini_in_custodie': masini_in_custodie,
            'programari_azi': programari_azi,
            'blocaje': blocaje,
            'situatia_parcului': situatia_parcului,
            'agenda': today_tasks,
            'activitate_in_lucru': activitate_in_lucru,
            'flux': flux,
        }

    def _flux_counts(self, company_id: int, today_date: date, company_ids=_NO_SCOPE) -> Dict[str, int]:
        """Flux 01 attention counts for the Azi dashboard (Task 12), each a
        fixed company-scoped aggregate (never per-row):

          receptii_in_clarificare   — cars whose association is still
                                        'În clarificare' and not yet 'Predat'.
          reparatii_cmr_deschise    — distinct cars with an open CMR repair.
          preaviz_scurt             — active delivery requests flagged
                                        short_notice (sub-2-day, warning only).
          livrari_2_zile_cu_blocaje — distinct cars with an active request due
                                        within the next 2 days that are still
                                        blocked (predare 'Blocat' or an open CMR
                                        repair). "Blocked" uses the same proxy
                                        as the register's delivery_blocked, not
                                        a re-derivation of readiness kinds.
        """
        c_clause, c_params = company_scope_clause('company_id', company_id, company_ids)
        d_clause, d_params = company_scope_clause('d.company_id', company_id, company_ids)
        v_clause, v_params = company_scope_clause('v.company_id', company_id, company_ids)
        dr_clause, dr_params = company_scope_clause('dr.company_id', company_id, company_ids)
        horizon = today_date + timedelta(days=_DELIVERY_HORIZON_DAYS)

        clarificare = self.query_one(
            f'SELECT COUNT(*) AS cnt FROM logistics_vehicles '
            f'WHERE {c_clause} AND association_status = %s AND predare <> %s',
            (*c_params, _ASSOCIATION_CLARIFICARE, _PREDARE_DELIVERED),
        )
        repairs = self.query_one(
            f'SELECT COUNT(DISTINCT d.vehicle_id) AS cnt FROM logistics_vehicle_damages d '
            f'WHERE {d_clause} AND d.source = %s AND d.repair_status = %s',
            (*d_params, _DAMAGE_SOURCE_CMR, _REPAIR_OPEN),
        )
        short_notice = self.query_one(
            f'SELECT COUNT(*) AS cnt FROM logistics_delivery_requests dr '
            f'WHERE {dr_clause} AND dr.status = ANY(%s) AND dr.short_notice = TRUE',
            (*dr_params, list(_REQUEST_ACTIVE)),
        )
        near_blocked = self.query_one(
            f'''
            SELECT COUNT(DISTINCT v.id) AS cnt
            FROM logistics_vehicles v
            JOIN logistics_delivery_requests dr
              ON dr.vehicle_id = v.id AND dr.status = ANY(%s)
            WHERE {v_clause}
              AND dr.delivery_date IS NOT NULL
              AND dr.delivery_date <= %s
              AND (v.predare = %s
                   OR EXISTS(SELECT 1 FROM logistics_vehicle_damages d
                             WHERE d.vehicle_id = v.id AND d.source = %s AND d.repair_status = %s))
            ''',
            (list(_REQUEST_ACTIVE), *v_params, horizon, _BLOCAT, _DAMAGE_SOURCE_CMR, _REPAIR_OPEN),
        )

        def _cnt(row):
            return row['cnt'] if row else 0

        return {
            'receptii_in_clarificare': _cnt(clarificare),
            'reparatii_cmr_deschise': _cnt(repairs),
            'preaviz_scurt': _cnt(short_notice),
            'livrari_2_zile_cu_blocaje': _cnt(near_blocked),
        }
