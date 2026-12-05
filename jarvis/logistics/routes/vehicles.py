"""Vehicle query routes — the browser-facing Parc register API.

This is the logged-in-user UI surface (NOT jarvis-alpha's server-to-server
intake feed in routes/intake.py) — gated by `@login_required` +
`@logistics_required` (can_access_logistics), with the acting company
resolved from `current_user` rather than a shared secret.

Phase-1 scope (see spine plan progress.md "spine perm" ruling): simple
same-company read — `current_user.company_id` only, no cross-company acting
switcher yet. Any multi-company acting view is Phase-2 (Setări →
Utilizatori). `can_access_logistics` (module-level gate) is wired; a more
granular `role_permissions_v2` matrix for logistics is still Phase-2.

No SQL here (per repo convention) — every query goes through
`LogisticsVehicleRepository.list_vehicles`. Exception mapping mirrors
routes/intake.py's documented convention:
  ValueError      -> 400
  anything else   -> 500 (logged)
"""
import logging
from functools import wraps

from flask import request, jsonify, abort, make_response
from flask_login import login_required, current_user

from core.organization.manager_utils import get_actable_company_ids
from logistics import logistics_bp
from logistics.repositories.vehicle_repository import LogisticsVehicleRepository
from logistics.services.vehicle_detail import build_vehicle_detail

logger = logging.getLogger('jarvis.logistics')

_vehicle_repo = LogisticsVehicleRepository()

# Query-string keys forwarded straight through to list_vehicles()'s filters
# dict when present and non-empty. location_id is handled separately (needs
# int coercion); company_id is never taken from the client -- it always
# comes from current_user below.
_PASSTHROUGH_FILTER_KEYS = ('q', 'destinatie', 'etapa', 'predare', 'sort', 'dir', 'blocked')


def _user_company_id():
    """The acting company for config reads (Setări: checklists, îngrijire,
    mapping rules…): the logged-in user's own company_id. The cross-company
    tenant switcher applies only to the vehicle-bearing views (register,
    board, Azi, calendar) via `_company_filters()` below — per-company config
    stays scoped to the caller's own company."""
    return getattr(current_user, 'company_id', None)


# ── Cross-company tenant switcher (mirrors carpark/routes/vehicles.py) ──
# The Parc register, Kanban board, Azi dashboard and Calendar support a
# "Toate Companiile" view. WHO sees what is identical to CarPark:
#   Admin (can_access_settings) -> every company;
#   everyone else -> own company + their org-responsable actable set.
# The three helpers below resolve that scope; the data stays protected
# because a caller can never widen past get_actable_company_ids().

def _acting_company_id():
    """Single acting company for a scoped read: a request-provided
    `company_id` when the caller may act on it (own + actable set; Admin =
    any), else 403. Absent/blank falls back to the user's own company.
    `all` is handled upstream in `_company_filters` and never reaches here."""
    cid = request.args.get('company_id')
    if cid not in (None, '', 'all'):
        try:
            cid_int = int(cid)
        except (TypeError, ValueError):
            cid_int = None
        if cid_int is not None:
            if not getattr(current_user, 'can_access_settings', False) \
                    and cid_int not in get_actable_company_ids(current_user.id):
                abort(make_response(jsonify({'error': 'Company not permitted'}), 403))
            return cid_int
    return getattr(current_user, 'company_id', None)


def _all_companies_scope():
    """Company ids for the 'Toate Companiile' view:
      None   -> every company (Admin picking Toate Companiile)
      [ids]  -> the non-Admin's actable set (own + org-responsable), sorted;
                falls back to [own], or [] when the user has no company.
    Mirrors GET /api/logistics/companies so the 'all' aggregate never exposes
    more than the switcher already lists."""
    if getattr(current_user, 'can_access_settings', False):
        return None
    ids = get_actable_company_ids(current_user.id)
    if not ids:
        own = getattr(current_user, 'company_id', None)
        return [own] if own else []
    return sorted(ids)


def _company_filters():
    """Resolve the request's tenant scope into repo filter keys, so the
    scoping logic lives in exactly one place:
      company_id=all -> {'company_ids': <None|list>}  (Toate Companiile)
      otherwise      -> {'company_id': <int|None>}    (single company)
    """
    if request.args.get('company_id') == 'all':
        return {'company_ids': _all_companies_scope()}
    return {'company_id': _acting_company_id()}


# ── Permission decorator ──
# Mirrors carpark_required (carpark/routes/vehicles.py) EXACTLY. Applied
# alongside @login_required on every browser-facing Parc route (vehicles,
# board, today, calendar, rules, locations, checklists, care-programs,
# users, tasks/move) -- NOT on the shared-secret jarvis-alpha intake feed
# (routes/intake.py), which never reads current_user's permission flags.

def logistics_required(f):
    """Require can_access_logistics permission on the user's role."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({'success': False, 'error': 'Authentication required'}), 401
        if not getattr(current_user, 'can_access_logistics', False):
            return jsonify({'success': False, 'error': 'Logistics access denied'}), 403
        return f(*args, **kwargs)
    return decorated


def delivery_surface_required(f):
    """Require EITHER can_access_logistics OR can_request_delivery (D7).

    The Sales delivery surface (request a delivery, change the date, manage
    the accessories list and documents — Tasks 7/9/11) is reachable by a
    full logistics user AND by a Sales user holding only the opt-in
    can_request_delivery grant. can_request_delivery alone never opens the
    rest of Parc (Kanban, register, task moves) — those stay behind
    logistics_required."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({'success': False, 'error': 'Authentication required'}), 401
        if not (getattr(current_user, 'can_access_logistics', False)
                or getattr(current_user, 'can_request_delivery', False)):
            return jsonify({'success': False, 'error': 'Delivery access denied'}), 403
        return f(*args, **kwargs)
    return decorated


@logistics_bp.route('/api/logistics/vehicles', methods=['GET'])
@login_required
@logistics_required
def list_vehicles():
    """Parc register — flat, filterable, sortable vehicle list.

    Query params: q, location_id, destinatie, etapa, predare, sort, dir.
    `company_id` is the tenant scope: `all` -> the Toate Companiile view
    (Admin: every company; others: their actable set); a numeric id ->
    that company if the caller may act on it (else 403); absent -> the
    caller's own company. So a request can never read a tenant it isn't
    permitted to (see _acting_company_id / _all_companies_scope).
    """
    filters = dict(_company_filters())

    for key in _PASSTHROUGH_FILTER_KEYS:
        value = request.args.get(key)
        if value:
            filters[key] = value

    location_id_raw = request.args.get('location_id')
    if location_id_raw:
        try:
            filters['location_id'] = int(location_id_raw)
        except (TypeError, ValueError):
            return jsonify({'error': 'location_id must be an integer'}), 400

    try:
        vehicles = _vehicle_repo.list_vehicles(filters)
        return jsonify({'vehicles': vehicles}), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error(
            'Parc register query failed (filters=%r): %s',
            filters, e, exc_info=True,
        )
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/companies', methods=['GET'])
@login_required
@logistics_required
def list_companies():
    """Companies for the Parc 'Toate Companiile' tenant switcher — the
    caller's own + org-responsable companies (Admin: all). Scoped identically
    to `_all_companies_scope()` so the dropdown and the 'all' aggregate offer
    exactly the same set."""
    if getattr(current_user, 'can_access_settings', False):
        company_ids = None
    else:
        company_ids = get_actable_company_ids(current_user.id)
    try:
        companies = _vehicle_repo.list_companies(company_ids=company_ids)
        return jsonify({'companies': companies}), 200
    except Exception as e:
        logger.error('Parc companies list failed: %s', e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


def _can_read_company(company_id) -> bool:
    """Whether the caller may read a vehicle belonging to `company_id`.
    Admin (can_access_settings) sees any; everyone else their own company +
    org-responsable actable set — the same scope the Parc register enforces."""
    if getattr(current_user, 'can_access_settings', False):
        return True
    if company_id is None:
        return False
    if company_id == getattr(current_user, 'company_id', None):
        return True
    return company_id in get_actable_company_ids(current_user.id)


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>', methods=['GET'])
@login_required
@logistics_required
def get_vehicle_detail(vehicle_id):
    """Fișa mașinii — one vehicle's full detail (identity, istoric, task-uri,
    checklist, îngrijire + read-only CarPark costuri/documente by VIN).
    404 when the vehicle doesn't exist; 403 when the caller may not read its
    company (same tenant scope as the register)."""
    try:
        detail = build_vehicle_detail(vehicle_id)
    except Exception as e:
        logger.error('Fișa detail failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
    if detail is None:
        return jsonify({'error': 'Not found'}), 404
    if not _can_read_company(detail['vehicle'].get('company_id')):
        abort(make_response(jsonify({'error': 'Company not permitted'}), 403))
    # Writes (add cost / upload document / add îngrijire) stay strictly
    # own-company — the cross-company tenant switcher is read-only. The frontend
    # hides the add/upload affordances when can_write is false.
    detail['can_write'] = (
        detail['vehicle'].get('company_id') == getattr(current_user, 'company_id', None)
    )
    return jsonify(detail), 200


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/checklist', methods=['POST'])
@login_required
@logistics_required
def toggle_checklist_item(vehicle_id):
    """Tick/untick one destination-checklist item for this car (Fișă →
    Activități). Body: `{label, done}`. Own-company WRITE only (the tenant
    switcher is read-only): another tenant's car 403s, a missing one 404s."""
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or vehicle.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403
    body = request.get_json(silent=True) or {}
    label = body.get('label')
    if not label:
        return jsonify({'error': 'label is required'}), 400
    _vehicle_repo.set_checklist_item(vehicle_id, caller, label, bool(body.get('done')))
    return jsonify({'ok': True}), 200
