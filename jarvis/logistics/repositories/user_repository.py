"""Logistics User Repository — read-only access to the shared `users`
table for Setări → Utilizatori (company's users + role).

Named `LogisticsUserRepository` (not `UserRepository`) to keep class
names unique across the codebase — `core/auth/repositories/
user_repository.py` already defines a `UserRepository` for the auth
module's own (much larger) surface.

Read-only by design: logistics never owns or mutates `users` (a shared
table across modules — per docs/CLAUDE.md "Module Boundaries", shared
*read* access is fine, cross-module *writes* are not). `password_hash` is
never selected, so there's no password data in this repo's result shape
even by accident.
"""
from typing import Any, Dict, List

from core.base_repository import BaseRepository


class LogisticsUserRepository(BaseRepository):
    """Read-only data access for `users`, scoped to one company."""

    def list_by_company(self, company_id: int) -> List[Dict[str, Any]]:
        """Users belonging to `company_id` with their role name — id,
        name, email, phone, is_active, role. Never selects password_hash
        or any other credential column."""
        return self.query_all(
            '''
            SELECT u.id, u.name, u.email, u.phone, u.is_active,
                   r.name AS role
            FROM users u
            LEFT JOIN roles r ON u.role_id = r.id
            WHERE u.company_id = %s
            ORDER BY u.name
            ''',
            (company_id,),
        )
