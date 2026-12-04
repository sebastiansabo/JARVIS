"""logistics_vehicle_damages CRUD — structured damage records on the Fișă."""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

DAMAGE_FIELDS = {
    'vehicle_id', 'company_id', 'zone', 'description', 'severity', 'photo_url', 'created_by',
    # Flux 01: CMR-vs-other source, repair lifecycle, importer claim tracking
    'source', 'repair_status', 'repair_closed_by', 'repair_closed_at',
    'claim_status', 'claim_sent_at', 'claim_notes',
}

# Flux 01 damage-lifecycle enums (Romanian with diacritics, defined once here;
# mirrored in frontend/src/api/logistics.ts when the damage UI lands).
DAMAGE_SOURCE_CMR = 'Daună CMR'
DAMAGE_SOURCE_OTHER = 'Altă daună'
REPAIR_OPEN = 'Deschisă'
REPAIR_CLOSED = 'Închisă'
CLAIM_TO_SEND = 'De trimis'
CLAIM_SENT = 'Trimis la importator'
CLAIM_ANSWERED = 'Răspuns primit'
CLAIM_CLOSED = 'Închis'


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

    def open_cmr_damages_for_reception(self, vehicle_id: int, cursor) -> int:
        """Within the reception transaction (shared cursor): open every CMR
        damage on the vehicle for repair and queue it for the importer claim
        (R6). Idempotent — re-running on an already-opened set just re-writes
        the same values. Returns the number of rows affected."""
        cursor.execute(
            'UPDATE logistics_vehicle_damages SET repair_status = %s, claim_status = %s '
            'WHERE vehicle_id = %s AND source = %s',
            (REPAIR_OPEN, CLAIM_TO_SEND, vehicle_id, DAMAGE_SOURCE_CMR),
        )
        return cursor.rowcount

    def get_by_id(self, damage_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one('SELECT * FROM logistics_vehicle_damages WHERE id = %s', (damage_id,))

    def delete(self, damage_id: int) -> int:
        return self.execute('DELETE FROM logistics_vehicle_damages WHERE id = %s', (damage_id,))
