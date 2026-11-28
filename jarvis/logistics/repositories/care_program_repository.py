"""Care Program Repository — Data access for logistics_care_programs
(Setări → Programe de îngrijire: periodic maintenance routines).

update()/delete() are company-scoped: `company_id` is always part of the
WHERE clause (never a plain `id` lookup), so a caller stuck with the wrong
tenant's id can't mutate/remove another company's program.
"""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

# Fields a caller may set via create()/update() (whitelist). `id`,
# `created_at` are server-controlled and excluded; `company_id` is settable
# on create (it establishes ownership) but not via update()'s patch — it's
# passed as its own `update()`/`delete()` argument instead, so a patch can
# never re-point a program to a different tenant.
CARE_PROGRAM_CREATE_FIELDS = {
    'company_id', 'name', 'interval_days', 'unit',
    'requires_measured_result', 'approval_state', 'is_active',
}
CARE_PROGRAM_UPDATE_FIELDS = CARE_PROGRAM_CREATE_FIELDS - {'company_id'}


class CareProgramRepository(BaseRepository):
    """Data access for logistics_care_programs."""

    def list(self, company_id: int) -> List[Dict[str, Any]]:
        return self.query_all(
            'SELECT * FROM logistics_care_programs WHERE company_id = %s ORDER BY name',
            (company_id,),
        )

    def get(self, program_id: int, company_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one(
            'SELECT * FROM logistics_care_programs WHERE id = %s AND company_id = %s',
            (program_id, company_id),
        )

    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        safe_data = {k: v for k, v in data.items() if k in CARE_PROGRAM_CREATE_FIELDS}
        # Carry-forward fix (Task 2 review): company_id was previously
        # unguarded here, so a caller that forgot to pass it would silently
        # insert a NULL-company orphan row instead of failing loudly. The
        # route MUST always pass company_id from current_user.
        if not safe_data.get('company_id'):
            raise ValueError('company_id is required')
        if not safe_data.get('name'):
            raise ValueError('name is required')

        columns = list(safe_data.keys())
        placeholders = ', '.join(['%s'] * len(columns))
        col_names = ', '.join(columns)
        values = [safe_data[c] for c in columns]

        return self.execute(
            f'INSERT INTO logistics_care_programs ({col_names}) VALUES ({placeholders}) RETURNING *',
            tuple(values),
            returning=True,
        )

    def update(self, program_id: int, patch: Dict[str, Any], company_id: int) -> Optional[Dict[str, Any]]:
        """Update a program's fields. Scoped to `company_id` — a program
        owned by a different company is left untouched and None is
        returned (rather than the unrelated company's own record)."""
        safe_data = {k: v for k, v in patch.items() if k in CARE_PROGRAM_UPDATE_FIELDS}
        if not safe_data:
            return self.get(program_id, company_id)

        sets = [f'{k} = %s' for k in safe_data]
        params = list(safe_data.values()) + [program_id, company_id]
        return self.execute(
            f"UPDATE logistics_care_programs SET {', '.join(sets)} "
            f"WHERE id = %s AND company_id = %s RETURNING *",
            tuple(params),
            returning=True,
        )

    def delete(self, program_id: int, company_id: int) -> int:
        """Delete a program. Scoped to `company_id` — returns the number of
        rows removed (0 if the program belongs to a different company or
        doesn't exist)."""
        return self.execute(
            'DELETE FROM logistics_care_programs WHERE id = %s AND company_id = %s',
            (program_id, company_id),
        )
