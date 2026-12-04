"""logistics_delivery_accessories — the ordered-accessories list Sales sends;
Logistics checks each one in the car (Task 8). status Comandat /
Accesoriu nepregătit / În mașină. Task 6 (readiness) only reads them (the
`accesoriu` blocker = any item not yet 'În mașină'); the full add/set
lifecycle is added in Task 8.
"""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

STATUS_ORDERED = 'Comandat'
STATUS_NOT_READY = 'Accesoriu nepregătit'
STATUS_IN_CAR = 'În mașină'

ACCESSORY_FIELDS = {
    'request_id', 'vehicle_id', 'company_id', 'name', 'status', 'eta', 'checked_by', 'checked_at',
}


class AccessoryRepository(BaseRepository):
    """Data access for logistics_delivery_accessories."""

    def create(self, data: Dict[str, Any], cursor=None) -> Dict[str, Any]:
        safe = {k: v for k, v in data.items() if k in ACCESSORY_FIELDS}
        if safe.get('vehicle_id') is None:
            raise ValueError('vehicle_id is required')
        if not safe.get('name'):
            raise ValueError('name is required')
        columns = list(safe.keys())
        placeholders = ', '.join(['%s'] * len(columns))
        sql = (f"INSERT INTO logistics_delivery_accessories ({', '.join(columns)}) "
               f"VALUES ({placeholders}) RETURNING *")
        values = tuple(safe[c] for c in columns)
        if cursor is not None:
            return self._execute_on_cursor(cursor, sql, values, returning=True)
        return self.execute(sql, values, returning=True)

    def get_by_id(self, accessory_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one('SELECT * FROM logistics_delivery_accessories WHERE id = %s', (accessory_id,))

    def list_for_vehicle(self, vehicle_id: int) -> List[Dict[str, Any]]:
        return self.query_all(
            'SELECT * FROM logistics_delivery_accessories WHERE vehicle_id = %s ORDER BY id ASC',
            (vehicle_id,),
        )

    def count_not_in_car(self, vehicle_id: int) -> int:
        """How many accessories are not yet 'În mașină' — the `accesoriu`
        readiness blocker is open while this is > 0."""
        row = self.query_one(
            'SELECT COUNT(*) AS cnt FROM logistics_delivery_accessories '
            'WHERE vehicle_id = %s AND status <> %s',
            (vehicle_id, STATUS_IN_CAR),
        )
        return int(row['cnt']) if row else 0

    def set_status(self, accessory_id: int, status: str, checked_by: Optional[int] = None,
                   eta=None, cursor=None) -> Optional[Dict[str, Any]]:
        sets = ['status = %s', 'checked_by = %s', 'checked_at = CURRENT_TIMESTAMP']
        params: list = [status, checked_by]
        if eta is not None:
            sets.append('eta = %s')
            params.append(eta)
        params.append(accessory_id)
        sql = f"UPDATE logistics_delivery_accessories SET {', '.join(sets)} WHERE id = %s RETURNING *"
        if cursor is not None:
            return self._execute_on_cursor(cursor, sql, tuple(params), returning=True)
        return self.execute(sql, tuple(params), returning=True)
