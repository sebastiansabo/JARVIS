"""logistics_vehicle_damages CRUD — structured damage records on the Fișă."""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

DAMAGE_FIELDS = {
    'vehicle_id', 'company_id', 'zone', 'description', 'severity', 'photo_url', 'created_by',
    # Flux 01: CMR-vs-other source, repair lifecycle, importer claim tracking
    'source', 'repair_status', 'repair_closed_by', 'repair_closed_at',
    'claim_status', 'claim_sent_at', 'claim_notes',
}


class DamageRepository(BaseRepository):
    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        safe = {k: v for k, v in data.items() if k in DAMAGE_FIELDS}
        if safe.get('vehicle_id') is None:
            raise ValueError('vehicle_id is required')
        columns = list(safe.keys())
        placeholders = ', '.join(['%s'] * len(columns))
        sql = (
            f"INSERT INTO logistics_vehicle_damages ({', '.join(columns)}) "
            f"VALUES ({placeholders}) RETURNING *"
        )
        return self.execute(sql, tuple(safe[c] for c in columns), returning=True)

    def list_by_vehicle(self, vehicle_id: int) -> List[Dict[str, Any]]:
        return self.query_all(
            'SELECT * FROM logistics_vehicle_damages WHERE vehicle_id = %s ORDER BY created_at DESC',
            (vehicle_id,),
        )

    def get_by_id(self, damage_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one('SELECT * FROM logistics_vehicle_damages WHERE id = %s', (damage_id,))

    def delete(self, damage_id: int) -> int:
        return self.execute('DELETE FROM logistics_vehicle_damages WHERE id = %s', (damage_id,))
