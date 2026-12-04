"""Outbound events — facts Parc exposes for jarvis-alpha to pull (Task 5, R6).
jarvis-alpha is the only writer of the Dispo table; Parc never calls it. It
enqueues an event (e.g. 'Livrat dealer' after reception), jarvis-alpha polls
`list_after` a per-tenant cursor and `ack`s once it has written the Dispo row.
Delivery is at-least-once (ack is idempotent), so handling must be idempotent.
"""
from typing import Any, Dict, List, Optional

from psycopg2.extras import Json

from core.base_repository import BaseRepository


class OutboundEventRepository(BaseRepository):
    """Data access for logistics_outbound_events."""

    def enqueue(self, company_id: int, order_ref: Optional[str], vin: Optional[str],
                code: str, payload: Dict[str, Any], cursor=None) -> Dict[str, Any]:
        """Append one outbound event. Runs on a shared cursor when given (so a
        reception can enqueue inside its own transaction). Returns the row."""
        sql = (
            'INSERT INTO logistics_outbound_events (company_id, order_ref, vin, code, payload) '
            'VALUES (%s, %s, %s, %s, %s) RETURNING *'
        )
        params = (company_id, order_ref, vin, code, Json(payload or {}))
        if cursor is not None:
            return self._execute_on_cursor(cursor, sql, params, returning=True)
        return self.execute(sql, params, returning=True)

    def list_after(self, company_id: int, after_id: int, limit: int) -> List[Dict[str, Any]]:
        """Up to `limit` events for a company with id > after_id, oldest first
        — the jarvis-alpha pull cursor. Company-scoped: one tenant never sees
        another's events."""
        return self.query_all(
            'SELECT * FROM logistics_outbound_events '
            'WHERE company_id = %s AND id > %s ORDER BY id ASC LIMIT %s',
            (company_id, after_id, limit),
        )

    def ack(self, company_id: int, up_to_id: int) -> int:
        """Mark every not-yet-delivered event up to and including up_to_id as
        delivered (idempotent — a re-ack of already-delivered events affects 0
        rows). Returns the number newly acked."""
        return self.execute(
            'UPDATE logistics_outbound_events SET delivered_at = CURRENT_TIMESTAMP '
            'WHERE company_id = %s AND id <= %s AND delivered_at IS NULL',
            (company_id, up_to_id),
        )
