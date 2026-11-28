"""Mapping Rule Repository — Data access for logistics_mapping_rules
("Reguli Dispo" — event -> action rules, versioned with a Simulare/Activ
mode per §3/§4.5 of the design spec).

Task 1 exposed the active-rules read path the intake pipeline consumes;
this adds the rule-builder CRUD (Setări → Reguli editor, Task 7 of the
workspace plan).

update()/delete() are company-scoped: `company_id` is always part of the
WHERE clause (never a plain `id` lookup), mirroring
CareProgramRepository's convention — a caller stuck with the wrong
tenant's id can't mutate/remove another company's rule.
"""
from typing import Any, Dict, List, Optional

from psycopg2.extras import Json

from core.base_repository import BaseRepository

_ACTIVE_MODE = 'Activ'
_VALID_MODES = {'Simulare', 'Activ'}

# Fields a caller may set via create()/update() (whitelist). `id`,
# `created_at`/`updated_at` are server-controlled and excluded;
# `company_id` is settable on create (it establishes ownership) but not
# via update()'s patch — it's passed as its own `update()`/`delete()`
# argument instead, so a patch can never re-point a rule to a different
# tenant.
MAPPING_RULE_CREATE_FIELDS = {
    'company_id', 'name', 'trigger_code', 'actions', 'rev', 'mode', 'is_active', 'created_by',
}
MAPPING_RULE_UPDATE_FIELDS = MAPPING_RULE_CREATE_FIELDS - {'company_id'}


class MappingRuleRepository(BaseRepository):
    """Data access for logistics_mapping_rules."""

    def get_active_rules(self, company_id: int = None, trigger_code: str = None) -> List[Dict[str, Any]]:
        """Published, live rules (mode='Activ', is_active=TRUE) — the
        published rule map the intake pipeline (`GET /api/logistics/intake/
        mapping`, a later task) and event processor apply. Optionally scoped
        to a company and/or a single trigger_code."""
        where = ['is_active = TRUE', 'mode = %s']
        params: list = [_ACTIVE_MODE]
        if company_id is not None:
            where.append('company_id = %s')
            params.append(company_id)
        if trigger_code is not None:
            where.append('trigger_code = %s')
            params.append(trigger_code)
        return self.query_all(
            f"SELECT * FROM logistics_mapping_rules WHERE {' AND '.join(where)} ORDER BY trigger_code, rev DESC",
            tuple(params),
        )

    def list_by_company(self, company_id: int) -> List[Dict[str, Any]]:
        """Every rule (any mode/active state) for one company — the
        Setări → Reguli editor's list, unlike get_active_rules() above
        which only ever shows the published (mode='Activ') map."""
        return self.query_all(
            'SELECT * FROM logistics_mapping_rules WHERE company_id = %s ORDER BY trigger_code, rev DESC, id',
            (company_id,),
        )

    def get(self, rule_id: int, company_id: int) -> Optional[Dict[str, Any]]:
        return self.query_one(
            'SELECT * FROM logistics_mapping_rules WHERE id = %s AND company_id = %s',
            (rule_id, company_id),
        )

    @staticmethod
    def _validate_mode(mode) -> None:
        """Raise unless `mode` is exactly one of _VALID_MODES — including
        when it's explicitly `None` (e.g. a client-sent `{"mode": null}`),
        which must 400 here rather than reach the column's NOT NULL
        constraint as an uncaught 500. Only call this when the caller
        actually intends to set `mode` to this value — see call sites,
        which gate on the key being present rather than passing
        `.get('mode')` unconditionally (that would wrongly reject
        update()'s common case of not touching mode at all, since an
        absent key's `.get()` also returns None).
        """
        if mode not in _VALID_MODES:
            raise ValueError(f'mode must be one of {sorted(_VALID_MODES)}')

    def create(self, data: Dict[str, Any]) -> Dict[str, Any]:
        safe_data = {k: v for k, v in data.items() if k in MAPPING_RULE_CREATE_FIELDS}
        if not safe_data.get('company_id'):
            raise ValueError('company_id is required')
        if not safe_data.get('trigger_code'):
            raise ValueError('trigger_code is required')
        safe_data.setdefault('mode', 'Simulare')
        # 'mode' is always present by this point (just defaulted above if
        # the caller didn't supply it), so this always validates the
        # final value -- including an explicit client-sent null.
        self._validate_mode(safe_data['mode'])
        safe_data.setdefault('rev', 1)
        safe_data.setdefault('is_active', True)
        if 'actions' in safe_data:
            safe_data['actions'] = Json(safe_data['actions'] or {})

        columns = list(safe_data.keys())
        placeholders = ', '.join(['%s'] * len(columns))
        col_names = ', '.join(columns)
        values = [safe_data[c] for c in columns]

        return self.execute(
            f'INSERT INTO logistics_mapping_rules ({col_names}) VALUES ({placeholders}) RETURNING *',
            tuple(values),
            returning=True,
        )

    def update(self, rule_id: int, patch: Dict[str, Any], company_id: int) -> Optional[Dict[str, Any]]:
        """Update a rule's fields. Scoped to `company_id` — a rule owned by
        a different company is left untouched and None is returned."""
        safe_data = {k: v for k, v in patch.items() if k in MAPPING_RULE_UPDATE_FIELDS}
        # Only validate when the caller actually included 'mode' in the
        # patch -- the common case (not touching mode at all) must not be
        # rejected just because `.get('mode')` would also return None.
        if 'mode' in safe_data:
            self._validate_mode(safe_data['mode'])
        if not safe_data:
            return self.get(rule_id, company_id)
        if 'actions' in safe_data:
            safe_data['actions'] = Json(safe_data['actions'] or {})

        sets = [f'{k} = %s' for k in safe_data] + ['updated_at = CURRENT_TIMESTAMP']
        params = list(safe_data.values()) + [rule_id, company_id]
        return self.execute(
            f"UPDATE logistics_mapping_rules SET {', '.join(sets)} "
            f"WHERE id = %s AND company_id = %s RETURNING *",
            tuple(params),
            returning=True,
        )

    def delete(self, rule_id: int, company_id: int) -> int:
        """Delete a rule. Scoped to `company_id` — returns the number of
        rows removed (0 if the rule belongs to a different company or
        doesn't exist)."""
        return self.execute(
            'DELETE FROM logistics_mapping_rules WHERE id = %s AND company_id = %s',
            (rule_id, company_id),
        )
