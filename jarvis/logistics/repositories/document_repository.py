"""logistics_vehicle_documents CRUD — the Fișa's logistics-own documents.

A row's `file_url` is either a Spaces object key (presigned for display) or an
external http(s)/Drive link (passed through). Add + delete only; rows carry their
own company_id, written strictly by own-company callers (routes/documents.py).
"""
from typing import Any, Dict, List, Optional

from core.base_repository import BaseRepository

DOCUMENT_FIELDS = {
    'vehicle_id', 'company_id', 'document_type', 'title',
    'file_url', 'mime_type', 'file_size', 'uploaded_by', 'expires_on',
}


class LogisticsDocumentRepository(BaseRepository):
    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        safe = {k: v for k, v in data.items() if k in DOCUMENT_FIELDS}
        if not safe.get('document_type'):
            raise ValueError('document_type is required')
        if safe.get('vehicle_id') is None:
            raise ValueError('vehicle_id is required')
        columns = list(safe.keys())
        placeholders = ', '.join(['%s'] * len(columns))
        sql = (
            f"INSERT INTO logistics_vehicle_documents ({', '.join(columns)}) "
            f"VALUES ({placeholders}) RETURNING *"
        )
        return self.execute(sql, tuple(safe[c] for c in columns), returning=True)

    def list_by_vehicle(self, vehicle_id: int) -> List[Dict[str, Any]]:
        return self.query_all(
            'SELECT * FROM logistics_vehicle_documents WHERE vehicle_id = %s ORDER BY created_at DESC',
            (vehicle_id,),
        )

    def get_by_id(self, doc_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one('SELECT * FROM logistics_vehicle_documents WHERE id = %s', (doc_id,))

    def delete(self, doc_id: int) -> int:
        return self.execute('DELETE FROM logistics_vehicle_documents WHERE id = %s', (doc_id,))

    def list_expiring(self, warn_days: int = 30) -> List[Dict[str, Any]]:
        """Documents already expired or expiring within `warn_days`, joined with
        their vehicle (order_ref/model) — feeds the daily expiry alert."""
        return self.query_all(
            '''
            SELECT d.id, d.company_id, d.document_type, d.title, d.expires_on,
                   d.vehicle_id, v.order_ref, v.model
            FROM logistics_vehicle_documents d
            JOIN logistics_vehicles v ON v.id = d.vehicle_id
            WHERE d.expires_on IS NOT NULL AND d.expires_on <= CURRENT_DATE + %s
            ORDER BY d.expires_on ASC
            ''',
            (warn_days,),
        )
