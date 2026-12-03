"""logistics_vehicle_costs CRUD — the Fișa's logistics-own cost lines.

Add + delete only (no edit this phase); rows carry their own company_id, written
strictly by own-company callers (routes/costs.py enforces that). Shown on the
Fișa alongside the read-only CarPark costs matched by VIN.
"""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

# Columns a caller may set; id/created_at are DB-managed.
COST_FIELDS = {
    'vehicle_id', 'company_id', 'cost_type', 'description',
    'amount', 'currency', 'incurred_on', 'created_by',
}


class LogisticsCostRepository(BaseRepository):
    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        safe = {k: v for k, v in data.items() if k in COST_FIELDS}
        if not safe.get('cost_type'):
            raise ValueError('cost_type is required')
        if safe.get('vehicle_id') is None:
            raise ValueError('vehicle_id is required')
        columns = list(safe.keys())
        placeholders = ', '.join(['%s'] * len(columns))
        sql = (
            f"INSERT INTO logistics_vehicle_costs ({', '.join(columns)}) "
            f"VALUES ({placeholders}) RETURNING *"
        )
        return self.execute(sql, tuple(safe[c] for c in columns), returning=True)

    def list_by_vehicle(self, vehicle_id: int) -> List[Dict[str, Any]]:
        return self.query_all(
            'SELECT * FROM logistics_vehicle_costs WHERE vehicle_id = %s ORDER BY created_at DESC',
            (vehicle_id,),
        )

    def get_by_id(self, cost_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one('SELECT * FROM logistics_vehicle_costs WHERE id = %s', (cost_id,))

    def delete(self, cost_id: int) -> int:
        return self.execute('DELETE FROM logistics_vehicle_costs WHERE id = %s', (cost_id,))
