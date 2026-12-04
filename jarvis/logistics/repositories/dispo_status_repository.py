"""Configurable Dispo-status catalog + role map (Task 5c, D1).

NO Dispo status string is hardcoded in Parc. jarvis-alpha publishes its
status catalog (`logistics_dispo_statuses`) and an admin maps statuses to
the four roles (`logistics_dispo_status_map`): `intrare_flux` (a car enters
the flow), `stoc_curtici` (a Curtici-stock mirror row), `livrat_dealer` (the
status reported back when the car is delivered to the dealer), and
`livrat_client` (the status reported back when the car is handed to the client
— the Predat terminus, Phase 2). The `Status Dispo` intake rule resolves a
payload's role from this map.

A status that is still mapped to a role but absent from the current catalog
is never dropped from the map — it is surfaced via `missing_in_dispo` so
Setări can warn that a mapped status no longer appears in the feed.

No Dispo status string is a literal here (the role names ARE the fixed
vocabulary); all status values are data.
"""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

# The four roles a Dispo status can play. Fixed vocabulary (a status->role
# map key), mirrored in the frontend; status values themselves are data.
DISPO_ROLES = ('intrare_flux', 'stoc_curtici', 'livrat_dealer', 'livrat_client')
# Precedence when one status is (mis)mapped to more than one role: an intake
# trigger wins over the outbound-only `livrat_dealer`/`livrat_client`, and
# entering the flow wins over a stock mirror.
_ROLE_PRECEDENCE = ('intrare_flux', 'stoc_curtici', 'livrat_dealer', 'livrat_client')


class DispoStatusRepository(BaseRepository):
    """Data access for logistics_dispo_statuses + logistics_dispo_status_map."""

    def replace_catalog(self, company_id: int, statuses: List[str]) -> List[str]:
        """Replace the published status catalog for a company, preserving the
        given order (position = index). Duplicates and empty strings are
        dropped, first occurrence wins. Touches ONLY the catalog — a status
        still mapped to a role is left in the map (surfaced via
        `missing_in_dispo`), never cascaded away. Returns the saved order."""
        clean: List[str] = []
        seen = set()
        for status in statuses or []:
            if isinstance(status, str) and status and status not in seen:
                seen.add(status)
                clean.append(status)

        def _work(cursor):
            cursor.execute('DELETE FROM logistics_dispo_statuses WHERE company_id = %s', (company_id,))
            for position, status in enumerate(clean):
                cursor.execute(
                    'INSERT INTO logistics_dispo_statuses (company_id, status, position) '
                    'VALUES (%s, %s, %s)',
                    (company_id, status, position),
                )

        self.execute_many(_work)
        return clean

    def get_catalog(self, company_id: int) -> List[str]:
        """The published status catalog for a company, in order."""
        rows = self.query_all(
            'SELECT status FROM logistics_dispo_statuses WHERE company_id = %s '
            'ORDER BY position, id',
            (company_id,),
        )
        return [r['status'] for r in rows]

    def get_role_map(self, company_id: int) -> Dict[str, List[str]]:
        """{role: [statuses]} for the three roles — every role key is always
        present (empty list when nothing is mapped to it)."""
        rows = self.query_all(
            'SELECT role, status FROM logistics_dispo_status_map WHERE company_id = %s '
            'ORDER BY role, status',
            (company_id,),
        )
        result: Dict[str, List[str]] = {role: [] for role in DISPO_ROLES}
        for r in rows:
            result.setdefault(r['role'], []).append(r['status'])
        return result

    def set_role_statuses(self, company_id: int, role: str, statuses: List[str],
                          updated_by: Optional[int] = None) -> List[str]:
        """Replace the set of statuses mapped to one role (full swap). Raises
        ValueError on an unknown role. A mapped status need not be in the
        catalog (manual entry is allowed; the discrepancy shows as
        `missing_in_dispo`)."""
        if role not in DISPO_ROLES:
            raise ValueError(f'unknown role: {role!r}')
        clean: List[str] = []
        seen = set()
        for status in statuses or []:
            if isinstance(status, str) and status and status not in seen:
                seen.add(status)
                clean.append(status)

        def _work(cursor):
            cursor.execute(
                'DELETE FROM logistics_dispo_status_map WHERE company_id = %s AND role = %s',
                (company_id, role),
            )
            for status in clean:
                cursor.execute(
                    'INSERT INTO logistics_dispo_status_map (company_id, role, status, updated_by) '
                    'VALUES (%s, %s, %s, %s)',
                    (company_id, role, status, updated_by),
                )

        self.execute_many(_work)
        return clean

    def get_role_for_status(self, company_id: int, status: str) -> Optional[str]:
        """The role a status plays for this company, or None when unmapped.
        When a status is (mis)mapped to several roles, the highest-precedence
        one wins (intake triggers over the outbound `livrat_dealer`)."""
        if not status:
            return None
        rows = self.query_all(
            'SELECT role FROM logistics_dispo_status_map WHERE company_id = %s AND status = %s',
            (company_id, status),
        )
        roles = {r['role'] for r in rows}
        for role in _ROLE_PRECEDENCE:
            if role in roles:
                return role
        return None

    def get_status_for_role(self, company_id: int, role: str) -> Optional[str]:
        """The single status configured for a role (the outbound side reports
        the `livrat_dealer` status back to jarvis-alpha), or None when none is
        mapped. When several are mapped, the first by name is returned."""
        if role not in DISPO_ROLES:
            raise ValueError(f'unknown role: {role!r}')
        row = self.query_one(
            'SELECT status FROM logistics_dispo_status_map '
            'WHERE company_id = %s AND role = %s ORDER BY status LIMIT 1',
            (company_id, role),
        )
        return row['status'] if row else None

    def missing_in_dispo(self, company_id: int) -> List[str]:
        """Statuses still mapped to a role but absent from the current
        catalog — Setări warns about these (the feed stopped publishing a
        status an admin had mapped)."""
        catalog = set(self.get_catalog(company_id))
        mapped: List[str] = []
        seen = set()
        for statuses in self.get_role_map(company_id).values():
            for status in statuses:
                if status not in catalog and status not in seen:
                    seen.add(status)
                    mapped.append(status)
        return mapped
