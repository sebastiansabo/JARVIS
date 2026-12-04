"""Dispo-stock mirror — the subset of Dispo rows still shown in the Curtici
stock, kept only so the yard VIN lookup can pre-fill an unmatched reception
(R2, Task 3). Not a vehicle, not a task. Unique per (company_id, vin); the
`Stoc Curtici` intake rule upserts on that key, and `Transport in derulare`
deletes the row once the car is actually on its way (no longer just stock).
"""
from typing import Any, Dict, Optional

from core.base_repository import BaseRepository

DISPO_STOCK_FIELDS = {'company_id', 'vin', 'order_ref', 'model', 'dispo_status', 'sales_advisor_name'}


class DispoStockRepository(BaseRepository):
    """Data access for logistics_dispo_stock."""

    def upsert(self, data: Dict[str, Any], cursor=None) -> Dict[str, Any]:
        """Insert or update the mirror row for (company_id, vin). Returns the
        saved row."""
        safe = {k: v for k, v in data.items() if k in DISPO_STOCK_FIELDS}
        if not safe.get('vin'):
            raise ValueError('vin is required')
        sql = '''
            INSERT INTO logistics_dispo_stock
                (company_id, vin, order_ref, model, dispo_status, sales_advisor_name)
            VALUES (%(company_id)s, %(vin)s, %(order_ref)s, %(model)s,
                    %(dispo_status)s, %(sales_advisor_name)s)
            ON CONFLICT (company_id, vin) DO UPDATE SET
                order_ref = EXCLUDED.order_ref,
                model = EXCLUDED.model,
                dispo_status = EXCLUDED.dispo_status,
                sales_advisor_name = EXCLUDED.sales_advisor_name,
                updated_at = CURRENT_TIMESTAMP
            RETURNING *
        '''
        params = {k: safe.get(k) for k in DISPO_STOCK_FIELDS}
        if cursor is not None:
            return self._execute_on_cursor(cursor, sql, params, returning=True)
        return self.execute(sql, params, returning=True)

    def get_by_vin(self, company_id: int, vin: str) -> Optional[Dict[str, Any]]:
        """The mirror row for a VIN in this company, or None."""
        return self.query_one(
            'SELECT * FROM logistics_dispo_stock WHERE company_id = %s AND vin = %s',
            (company_id, vin),
        )

    def delete_by_vin(self, company_id: int, vin: str, cursor=None) -> int:
        """Drop the mirror row once the car leaves the Curtici stock (it's
        become a real vehicle in transit). No-op when there's no row."""
        sql = 'DELETE FROM logistics_dispo_stock WHERE company_id = %s AND vin = %s'
        if cursor is not None:
            cursor.execute(sql, (company_id, vin))
            return cursor.rowcount
        return self.execute(sql, (company_id, vin))
