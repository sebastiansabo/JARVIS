"""Group Repository — Parc role-groups (Dispo, Logistică, Vânzări, Service).

JARVIS has roles but no user-group table (D6 of the Flux 01 plan), so Parc
owns `logistics_group_members`. Groups drive notifications (who is told about
a missing car, a CMR damage, a short-notice request) and who may close which
step (only Service closes a repair / the technical check, only Dispo sets the
warranty date, …). Writes are own-company; membership rows carry company_id.
"""
from typing import Any, Dict, List

from core.base_repository import BaseRepository

# The four Parc role-groups. The only values `group_name` may take — routes
# validate against this set before any write. Mirrored in the frontend editor.
GROUPS = ('Dispo', 'Logistică', 'Vânzări', 'Service')


class GroupRepository(BaseRepository):
    """Data access for logistics_group_members."""

    def members(self, company_id: int, group_name: str) -> List[Dict[str, Any]]:
        """The users in `group_name` for `company_id`. Each row carries
        user_id plus the user's name/email (LEFT JOIN — a membership for a
        user no longer in `users` still lists, with name/email NULL, so the
        editor can show and remove it). Ordered by name, then user_id."""
        return self.query_all(
            '''
            SELECT gm.id, gm.user_id, u.name, u.email
            FROM logistics_group_members gm
            LEFT JOIN users u ON gm.user_id = u.id
            WHERE gm.company_id = %s AND gm.group_name = %s
            ORDER BY u.name NULLS LAST, gm.user_id
            ''',
            (company_id, group_name),
        )

    def is_member(self, user_id: int, group_name: str) -> bool:
        """True if `user_id` belongs to `group_name` (in any company — a user
        belongs to one company, so company_id is not a disambiguator here).
        Used by the step-close gates (only a Service member closes a repair…).
        """
        row = self.query_one(
            'SELECT 1 FROM logistics_group_members WHERE user_id = %s AND group_name = %s LIMIT 1',
            (user_id, group_name),
        )
        return row is not None

    def replace_members(self, company_id: int, group_name: str,
                        user_ids: List[int]) -> List[Dict[str, Any]]:
        """Replace the full membership of `group_name` for `company_id` with
        `user_ids` (a full swap, not an append), atomically. Duplicate ids are
        collapsed. Returns the new membership (via members())."""
        unique_ids = list(dict.fromkeys(user_ids))  # dedup, keep order

        def _txn(cursor):
            cursor.execute(
                'DELETE FROM logistics_group_members WHERE company_id = %s AND group_name = %s',
                (company_id, group_name),
            )
            for uid in unique_ids:
                cursor.execute(
                    'INSERT INTO logistics_group_members (company_id, group_name, user_id) '
                    'VALUES (%s, %s, %s)',
                    (company_id, group_name, uid),
                )

        self.execute_many(_txn)
        return self.members(company_id, group_name)
