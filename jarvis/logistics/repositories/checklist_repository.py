"""Checklist Repository — Data access for logistics_checklists (Setări →
Checklist: one checklist per destinatie, per company).

`(company_id, destinatie)` is UNIQUE on the table — every write goes through
upsert_for_destinatie(), which targets that constraint via
`ON CONFLICT ... DO UPDATE` so a caller never has to check "does a row
already exist for this destinatie" before saving.
"""
from typing import Any, Dict, List, Optional

from psycopg2.extras import Json

from core.base_repository import BaseRepository


class ChecklistRepository(BaseRepository):
    """Data access for logistics_checklists."""

    def list_by_company(self, company_id: int) -> List[Dict[str, Any]]:
        """All checklists (one per destinatie) for a company."""
        return self.query_all(
            'SELECT * FROM logistics_checklists WHERE company_id = %s ORDER BY destinatie',
            (company_id,),
        )

    def get(self, company_id: int, destinatie: str) -> Optional[Dict[str, Any]]:
        """The checklist for a single destinatie, or None if never saved."""
        return self.query_one(
            'SELECT * FROM logistics_checklists WHERE company_id = %s AND destinatie = %s',
            (company_id, destinatie),
        )

    def upsert_for_destinatie(self, company_id: int, destinatie: str, items: list) -> Dict[str, Any]:
        """Insert or update the checklist for `destinatie`, keyed on the
        UNIQUE (company_id, destinatie) constraint. Returns the saved row.
        """
        return self.execute(
            '''
            INSERT INTO logistics_checklists (company_id, destinatie, items)
            VALUES (%s, %s, %s)
            ON CONFLICT (company_id, destinatie) DO UPDATE
                SET items = EXCLUDED.items,
                    updated_at = CURRENT_TIMESTAMP
            RETURNING *
            ''',
            (company_id, destinatie, Json(items)),
            returning=True,
        )
