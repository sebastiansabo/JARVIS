"""Location Repository — Data access for logistics_locations and
logistics_positions (the physical yard map: location -> bays).

update_location()/delete_location() (and the Position equivalents) are
company-scoped: `company_id` is always part of the WHERE clause (never a
plain `id` lookup), mirroring CareProgramRepository's convention — a
caller stuck with the wrong tenant's id can't mutate/remove another
company's location/position. `get_location_by_id`/`get_position_by_id`
stay UNSCOPED on purpose — `services/moves.py` uses them for an internal
lookup during reception confirmation, where the caller has already
established the task/vehicle's own company via its own guard; the
company-scoped `get_location_for_company`/`get_position_for_company`
below are for routes that need to prove ownership themselves (e.g. the
Setări → Locații nested-positions endpoints).
"""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

LOCATION_FIELDS = {'name', 'code', 'company_id', 'is_active'}
POSITION_FIELDS = {'location_id', 'code', 'company_id', 'is_active'}

# Fields a caller may set via update_location()/update_position() (as
# opposed to create, which also allows `company_id`/`location_id` to
# establish ownership). `company_id` is excluded from both so a patch can
# never re-point a row to a different tenant; `location_id` is additionally
# excluded from positions so a patch can never move a bay to a different
# location out from under its own tenant check -- mirrors
# CareProgramRepository/MappingRuleRepository's CREATE_FIELDS - {'company_id'}
# convention.
LOCATION_UPDATE_FIELDS = LOCATION_FIELDS - {'company_id'}
POSITION_UPDATE_FIELDS = POSITION_FIELDS - {'company_id', 'location_id'}


class LocationRepository(BaseRepository):
    """Data access for logistics_locations."""

    def list_locations(self, company_id: int = None, active_only: bool = True) -> List[Dict[str, Any]]:
        where = []
        params: list = []
        if active_only:
            where.append('is_active = TRUE')
        if company_id is not None:
            where.append('company_id = %s')
            params.append(company_id)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ''
        return self.query_all(
            f'SELECT * FROM logistics_locations {where_sql} ORDER BY name',
            tuple(params),
        )

    def get_location_by_id(self, location_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one('SELECT * FROM logistics_locations WHERE id = %s', (location_id,))

    def get_location_for_company(self, location_id: int, company_id: int) -> Optional[Dict[str, Any]]:
        """Company-scoped lookup — used by routes to prove ownership
        before a mutate (including nested position create/delete)."""
        return self.query_one(
            'SELECT * FROM logistics_locations WHERE id = %s AND company_id = %s',
            (location_id, company_id),
        )

    def create_location(self, data: Dict[str, Any]) -> Dict[str, Any]:
        safe_data = {k: v for k, v in data.items() if k in LOCATION_FIELDS}
        if not safe_data.get('company_id'):
            raise ValueError('company_id is required')
        if not safe_data.get('name') or not safe_data.get('code'):
            raise ValueError('name and code are required')
        columns = list(safe_data.keys())
        return self.execute(
            f"INSERT INTO logistics_locations ({', '.join(columns)}) "
            f"VALUES ({', '.join(['%s'] * len(columns))}) RETURNING *",
            tuple(safe_data[c] for c in columns), returning=True
        )

    def update_location(self, location_id: int, patch: Dict[str, Any], company_id: int) -> Optional[Dict[str, Any]]:
        """Update a location's fields. Scoped to `company_id` — a location
        owned by a different company is left untouched and None is
        returned (rather than the unrelated company's own record).
        `company_id` itself is excluded from the patch whitelist (see
        LOCATION_UPDATE_FIELDS) so a caller can never re-point a row to a
        different tenant via the patch body."""
        safe_data = {k: v for k, v in patch.items() if k in LOCATION_UPDATE_FIELDS}
        if not safe_data:
            return self.get_location_for_company(location_id, company_id)
        sets = [f'{k} = %s' for k in safe_data]
        params = list(safe_data.values()) + [location_id, company_id]
        return self.execute(
            f"UPDATE logistics_locations SET {', '.join(sets)} WHERE id = %s AND company_id = %s RETURNING *",
            tuple(params), returning=True
        )

    def delete_location(self, location_id: int, company_id: int) -> int:
        """Delete a location. Scoped to `company_id` — returns the number
        of rows removed (0 if owned by a different company or doesn't
        exist). Cascades to its positions (logistics_positions.location_id
        is ON DELETE CASCADE)."""
        return self.execute(
            'DELETE FROM logistics_locations WHERE id = %s AND company_id = %s',
            (location_id, company_id),
        )


class PositionRepository(BaseRepository):
    """Data access for logistics_positions (bays within a location)."""

    def list_positions(self, location_id: int = None, active_only: bool = True) -> List[Dict[str, Any]]:
        where = []
        params: list = []
        if active_only:
            where.append('is_active = TRUE')
        if location_id is not None:
            where.append('location_id = %s')
            params.append(location_id)
        where_sql = f"WHERE {' AND '.join(where)}" if where else ''
        return self.query_all(
            f'SELECT * FROM logistics_positions {where_sql} ORDER BY code',
            tuple(params),
        )

    def get_position_by_id(self, position_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one('SELECT * FROM logistics_positions WHERE id = %s', (position_id,))

    def get_position_for_company(self, position_id: int, company_id: int) -> Optional[Dict[str, Any]]:
        """Company-scoped lookup — used by routes to prove ownership
        before a mutate."""
        return self.query_one(
            'SELECT * FROM logistics_positions WHERE id = %s AND company_id = %s',
            (position_id, company_id),
        )

    def create_position(self, data: Dict[str, Any]) -> Dict[str, Any]:
        safe_data = {k: v for k, v in data.items() if k in POSITION_FIELDS}
        if not safe_data.get('company_id'):
            raise ValueError('company_id is required')
        if not safe_data.get('location_id') or not safe_data.get('code'):
            raise ValueError('location_id and code are required')
        columns = list(safe_data.keys())
        return self.execute(
            f"INSERT INTO logistics_positions ({', '.join(columns)}) "
            f"VALUES ({', '.join(['%s'] * len(columns))}) RETURNING *",
            tuple(safe_data[c] for c in columns), returning=True
        )

    def update_position(self, position_id: int, patch: Dict[str, Any], company_id: int) -> Optional[Dict[str, Any]]:
        """Update a position's fields. Scoped to `company_id` (see class
        docstring note on get_position_by_id for why plain lookups by `id`
        alone are still kept around for internal callers). `company_id` and
        `location_id` are both excluded from the patch whitelist (see
        POSITION_UPDATE_FIELDS) so a caller can never re-point a bay to a
        different tenant or a different location via the patch body."""
        safe_data = {k: v for k, v in patch.items() if k in POSITION_UPDATE_FIELDS}
        if not safe_data:
            return self.get_position_for_company(position_id, company_id)
        sets = [f'{k} = %s' for k in safe_data]
        params = list(safe_data.values()) + [position_id, company_id]
        return self.execute(
            f"UPDATE logistics_positions SET {', '.join(sets)} WHERE id = %s AND company_id = %s RETURNING *",
            tuple(params), returning=True
        )

    def delete_position(self, position_id: int, company_id: int) -> int:
        """Delete a position. Scoped to `company_id` — returns the number
        of rows removed (0 if owned by a different company or doesn't
        exist)."""
        return self.execute(
            'DELETE FROM logistics_positions WHERE id = %s AND company_id = %s',
            (position_id, company_id),
        )
