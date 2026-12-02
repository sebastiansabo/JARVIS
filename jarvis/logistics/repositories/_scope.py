"""Shared tenant-scope SQL helper for the logistics read repositories.

Mirrors the CarPark catalog pattern (jarvis/carpark/repositories/
vehicle_repository.py): every browser-facing list query is scoped either to a
single company (`company_id`) or, for the "Toate Companiile" tenant view, to a
set of companies (`company_ids`) — None meaning "every company" (Admin), []
meaning "nothing", a list meaning `IN (...)`.
"""

# Sentinel: "no multi-company scope supplied" — distinct from company_ids=None,
# which deliberately means "every company" (the Admin 'Toate Companiile' view).
_NO_SCOPE = object()


def company_scope_clause(column: str, company_id=None, company_ids=_NO_SCOPE):
    """Build a company-scope SQL WHERE fragment for a logistics list query.

    `company_ids`, when supplied (i.e. not `_NO_SCOPE`), takes precedence and
    encodes the 'Toate Companiile' scope:
      None   -> no filter (every company — Admin picking Toate Companiile)
      []     -> '1 = 0' (caller may view no company — returns nothing)
      [ids]  -> 'col IN (%s, ...)'
    Otherwise `company_id` keeps the original single-company behavior:
      truthy -> 'col = %s'; falsy -> '1 = 0' (never an unscoped full-table
      read — a missing single-company scope must fail closed, not leak every
      tenant).

    Returns (clause, params_list) — `clause` is always a non-empty string.
    """
    if company_ids is not _NO_SCOPE:
        if company_ids is None:
            return '1 = 1', []
        if not company_ids:
            return '1 = 0', []
        placeholders = ', '.join(['%s'] * len(company_ids))
        return f'{column} IN ({placeholders})', [int(i) for i in company_ids]
    if company_id:
        return f'{column} = %s', [int(company_id)]
    return '1 = 0', []
