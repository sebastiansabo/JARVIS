"""logistics_delivery_requests — Sales' request to prepare a car for handover
(Task 7). One ACTIVE request per vehicle (status Solicitată/Reprogramată;
Anulată is inactive). Task 6 (readiness) only reads the active request; the
full lifecycle (date changes, provisional→firm) is added in Task 7.
"""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

# status values (Romanian, defined once; mirrored in frontend when rendered).
STATUS_REQUESTED = 'Solicitată'
STATUS_RESCHEDULED = 'Reprogramată'
STATUS_CANCELLED = 'Anulată'
_ACTIVE_STATUSES = (STATUS_REQUESTED, STATUS_RESCHEDULED)

DELIVERY_REQUEST_FIELDS = {
    'vehicle_id', 'company_id', 'requested_by', 'sales_user_id', 'delivery_date',
    'short_notice', 'provisional', 'status', 'warranty_start_date', 'plates_status',
    'fiscal_cert_document_id', 'insurance_document_id',
}


class DeliveryRequestRepository(BaseRepository):
    """Data access for logistics_delivery_requests."""

    def create(self, data: Dict[str, Any], cursor=None) -> Dict[str, Any]:
        safe = {k: v for k, v in data.items() if k in DELIVERY_REQUEST_FIELDS}
        if safe.get('vehicle_id') is None:
            raise ValueError('vehicle_id is required')
        columns = list(safe.keys())
        placeholders = ', '.join(['%s'] * len(columns))
        sql = (f"INSERT INTO logistics_delivery_requests ({', '.join(columns)}) "
               f"VALUES ({placeholders}) RETURNING *")
        values = tuple(safe[c] for c in columns)
        if cursor is not None:
            return self._execute_on_cursor(cursor, sql, values, returning=True)
        return self.execute(sql, values, returning=True)

    def get_by_id(self, request_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one('SELECT * FROM logistics_delivery_requests WHERE id = %s', (request_id,))

    def get_active(self, vehicle_id: int) -> Optional[Dict[str, Any]]:
        """The one active (not Anulată) request for a vehicle, newest first."""
        return self.query_one(
            'SELECT * FROM logistics_delivery_requests '
            'WHERE vehicle_id = %s AND status = ANY(%s) ORDER BY id DESC LIMIT 1',
            (vehicle_id, list(_ACTIVE_STATUSES)),
        )

    def update(self, request_id: int, patch: Dict[str, Any], cursor=None) -> Optional[Dict[str, Any]]:
        safe = {k: v for k, v in patch.items() if k in DELIVERY_REQUEST_FIELDS}
        if not safe:
            return self.get_by_id(request_id)
        sets = [f'{k} = %s' for k in safe]
        sets.append('updated_at = CURRENT_TIMESTAMP')
        params = list(safe.values()) + [request_id]
        sql = f"UPDATE logistics_delivery_requests SET {', '.join(sets)} WHERE id = %s RETURNING *"
        if cursor is not None:
            return self._execute_on_cursor(cursor, sql, tuple(params), returning=True)
        return self.execute(sql, tuple(params), returning=True)

    def list_by_vehicle(self, vehicle_id: int) -> List[Dict[str, Any]]:
        return self.query_all(
            'SELECT * FROM logistics_delivery_requests WHERE vehicle_id = %s ORDER BY id DESC',
            (vehicle_id,),
        )
