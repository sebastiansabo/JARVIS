"""Read-only data access for first-party integrations.

Sources the JARVIS **company structure** (the existing ``companies`` table) as the
single source of truth for which tenants exist — no parallel membership store.
Only ``is_active`` companies are selectable as BUSINESS CONTROL tenants.
"""
from core.base_repository import BaseRepository


class IntegrationsRepository(BaseRepository):
    """Company-structure reads for the BUSINESS CONTROL multi-tenant selector."""

    def list_active_companies(self) -> list:
        """All active companies, ordered by name. Each: {id, company}."""
        return self.query_all(
            'SELECT id, company FROM companies WHERE is_active = TRUE ORDER BY company'
        ) or []

    def get_active_company(self, company_id):
        """A single active company by id, or None (also None for a NULL id)."""
        if company_id is None:
            return None
        return self.query_one(
            'SELECT id, company FROM companies WHERE id = %s AND is_active = TRUE',
            (company_id,),
        )

    def list_company_access_candidates(self, company_id):
        """Minimal identities only; role permissions are checked by the route."""
        return self.query_all('''
            SELECT u.id, u.email, u.name, u.role_id, r.can_access_settings
            FROM users u LEFT JOIN roles r ON r.id = u.role_id
            WHERE u.is_active = TRUE
              AND (u.company_id = %s OR r.can_access_settings = TRUE)
            ORDER BY u.name, u.id
        ''', (company_id,)) or []

    def search_active_company_users(self, company_id, query='', limit=20):
        """Active company identities for tenant-scoped advisor mapping.

        This intentionally does not filter by BUSINESS CONTROL permissions: a
        salesperson can be mapped in Alpha without being an Alpha user.
        """
        needle = f"%{query.strip()}%"
        return self.query_all('''
            SELECT u.id, u.email, u.name
            FROM users u
            WHERE u.is_active = TRUE
              AND u.company_id = %s
              AND (%s = '' OR u.name ILIKE %s OR COALESCE(u.email, '') ILIKE %s)
            ORDER BY u.name, u.id
            LIMIT %s
        ''', (company_id, query.strip(), needle, needle, limit)) or []
