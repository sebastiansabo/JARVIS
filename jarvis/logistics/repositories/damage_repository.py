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

    def has_open_cmr_repair(self, vehicle_id: int) -> bool:
        """True while the vehicle has any CMR damage still open for repair —
        the `reparatie` readiness blocker (Task 6). Looks only at
        repair_status; the claim lifecycle never affects readiness (R8)."""
        row = self.query_one(
            'SELECT 1 FROM logistics_vehicle_damages '
            'WHERE vehicle_id = %s AND source = %s AND repair_status = %s LIMIT 1',
            (vehicle_id, DAMAGE_SOURCE_CMR, REPAIR_OPEN),
        )
        return row is not None

    def close_cmr_repairs(self, vehicle_id: int, closed_by: Optional[int], cursor) -> int:
        """Close every open CMR repair on the vehicle (R9), stamping who/when,
        inside the repair-task's Finalizat transaction (shared cursor).
        Returns the number of rows closed."""
        cursor.execute(
            'UPDATE logistics_vehicle_damages SET repair_status = %s, repair_closed_by = %s, '
            'repair_closed_at = CURRENT_TIMESTAMP '
            'WHERE vehicle_id = %s AND source = %s AND repair_status = %s',
            (REPAIR_CLOSED, closed_by, vehicle_id, DAMAGE_SOURCE_CMR, REPAIR_OPEN),
        )
        return cursor.rowcount

    def update_claim(self, damage_id: int, claim_status: Optional[str] = None,
                     claim_notes: Optional[str] = None, set_sent_at: bool = False) -> Dict[str, Any]:
        """Update the importer-claim fields on a damage (R8). Sets claim_sent_at
        when `set_sent_at` (the claim moved to 'Trimis la importator'). Returns
        the updated row."""
        sets, params = [], []
        if claim_status is not None:
            sets.append('claim_status = %s')
            params.append(claim_status)
        if claim_notes is not None:
            sets.append('claim_notes = %s')
            params.append(claim_notes)
        if set_sent_at:
            sets.append('claim_sent_at = CURRENT_TIMESTAMP')
        if not sets:
            return self.get_by_id(damage_id)
        params.append(damage_id)
        return self.execute(
            f"UPDATE logistics_vehicle_damages SET {', '.join(sets)} WHERE id = %s RETURNING *",
            tuple(params), returning=True,
        )

    def delete(self, damage_id: int) -> int:
        return self.execute('DELETE FROM logistics_vehicle_damages WHERE id = %s', (damage_id,))
