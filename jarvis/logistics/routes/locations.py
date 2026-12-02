"""Locații CRUD routes — Setări → Locații (yard map: locations + their
positions/bays, Task 8 of the workspace plan).

Same surface as routes/vehicles.py — gated by `@login_required`, with the
acting company resolved from `current_user` via the shared
`_user_company_id()` helper (imported from vehicles.py).

No SQL here (per repo convention) — every query/write goes through
`LocationRepository`/`PositionRepository`. Exception mapping mirrors
routes/vehicles.py's documented convention: `ValueError -> 400`, extended
with the two DB-constraint cases a malformed/duplicate body can hit on
create/update:
  psycopg2.IntegrityError (duplicate `code`, FK, etc.) -> 400
  psycopg2.DataError      (over-length/malformed value)  -> 400
anything else -> 500 (logged). Both must be caught ahead of a DB-level
constraint violation surfacing as an uncaught 500 — this is validation
the DB enforces, not an unexpected server error.

Default seed: a brand-new company has no locations yet, so the first
`GET` seeds the three default yards + their bays before returning the
list.
"""
import logging

import psycopg2
from flask import request, jsonify
from flask_login import login_required

from logistics import logistics_bp
from logistics.repositories.location_repository import LocationRepository, PositionRepository
from .vehicles import _user_company_id, logistics_required

logger = logging.getLogger('jarvis.logistics')

_location_repo = LocationRepository()
_position_repo = PositionRepository()

# Seeded once per company, the first time its Locații list is ever empty.
_DEFAULT_LOCATIONS = (
    {'name': 'Calea Turzii', 'positions': ['A-01', 'A-02', 'A-03', 'B-01', 'B-02', 'Rampă 1']},
    {'name': 'Calea Florești', 'positions': ['R-01', 'R-02', 'Atelier']},
    {'name': 'Showroom Audi', 'positions': ['E-01', 'E-02']},
)


def _default_location_code(name: str, company_id: int) -> str:
    """A company-suffixed code derived from `name`.

    `logistics_locations.code` is UNIQUE *globally* (not per company — see
    schema_logistics.py), but every company that hasn't configured its own
    Locații yet lands on this exact same default name list. Without the
    company_id suffix, the second company to ever hit this seed path would
    fail on a UNIQUE violation when it tried to insert the identical
    'Calea Turzii' location code the first company already took.
    """
    base = ''.join(ch for ch in name.upper() if ch.isalnum()) or 'LOC'
    return f'{base[:16]}-{company_id}'


def _seed_default_locations(company_id):
    for default in _DEFAULT_LOCATIONS:
        location = _location_repo.create_location({
            'name': default['name'],
            'code': _default_location_code(default['name'], company_id),
            'company_id': company_id,
        })
        for position_code in default['positions']:
            _position_repo.create_position({
                'location_id': location['id'],
                'code': position_code,
                'company_id': company_id,
            })


def _serialize_locations(company_id):
    locations = _location_repo.list_locations(company_id=company_id, active_only=False)
    for location in locations:
        location['positions'] = _position_repo.list_positions(location_id=location['id'], active_only=False)
    return locations


@logistics_bp.route('/api/logistics/locations', methods=['GET'])
@login_required
@logistics_required
def list_locations():
    """All locations (with nested positions) for the caller's company,
    seeding the three defaults on first use (see module docstring)."""
    company_id = _user_company_id()
    try:
        if not _location_repo.list_locations(company_id=company_id, active_only=False):
            _seed_default_locations(company_id)
        return jsonify({'locations': _serialize_locations(company_id)}), 200
    except Exception as e:
        logger.error('Locations list failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/locations', methods=['POST'])
@login_required
@logistics_required
def create_location():
    """Create a location under the caller's own company. Body: {name,
    code, is_active?}. `company_id` always comes from current_user."""
    company_id = _user_company_id()
    body = request.get_json(silent=True) or {}
    data = {**body, 'company_id': company_id}
    try:
        location = _location_repo.create_location(data)
        location['positions'] = []
        return jsonify({'location': location}), 201
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except psycopg2.IntegrityError:
        return jsonify({'error': 'Cod duplicat'}), 400
    except psycopg2.DataError:
        return jsonify({'error': 'Date invalide'}), 400
    except Exception as e:
        logger.error('Location create failed (company_id=%r): %s', company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/locations/<int:location_id>', methods=['PUT'])
@login_required
@logistics_required
def update_location(location_id):
    """Update a location. Company-scoped: a location owned by another
    tenant 404s (LocationRepository.update_location() can't tell "not
    found" from "not yours" either, since both share the same WHERE
    clause — a 404 here doesn't leak which case it was)."""
    company_id = _user_company_id()
    body = request.get_json(silent=True) or {}
    try:
        location = _location_repo.update_location(location_id, body, company_id)
        if location is None:
            return jsonify({'error': f'location {location_id} not found'}), 404
        location['positions'] = _position_repo.list_positions(location_id=location_id, active_only=False)
        return jsonify({'location': location}), 200
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except psycopg2.IntegrityError:
        return jsonify({'error': 'Cod duplicat'}), 400
    except psycopg2.DataError:
        return jsonify({'error': 'Date invalide'}), 400
    except Exception as e:
        logger.error('Location update failed (location_id=%r, company_id=%r): %s', location_id, company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/locations/<int:location_id>', methods=['DELETE'])
@login_required
@logistics_required
def delete_location(location_id):
    """Delete a location (cascades to its positions). Company-scoped (see
    update_location's docstring)."""
    company_id = _user_company_id()
    try:
        deleted = _location_repo.delete_location(location_id, company_id)
        if deleted == 0:
            return jsonify({'error': f'location {location_id} not found'}), 404
        return jsonify({'result': 'deleted'}), 200
    except Exception as e:
        logger.error('Location delete failed (location_id=%r, company_id=%r): %s', location_id, company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/locations/<int:location_id>/positions', methods=['POST'])
@login_required
@logistics_required
def create_position(location_id):
    """Create a position (bay) under one of the caller's own locations.
    Body: {code, is_active?}.

    Cross-tenant write guard: the target location must belong to the
    caller's own company — checked explicitly here (not left to a FK or
    to `create_position`'s own company_id guard) so a location_id from
    another tenant 404s rather than creating a position whose
    company_id/location_id pair straddle two different tenants.
    """
    company_id = _user_company_id()
    location = _location_repo.get_location_for_company(location_id, company_id)
    if location is None:
        return jsonify({'error': f'location {location_id} not found'}), 404

    body = request.get_json(silent=True) or {}
    data = {
        'code': body.get('code'),
        'is_active': body.get('is_active', True),
        'location_id': location_id,
        'company_id': company_id,
    }
    try:
        position = _position_repo.create_position(data)
        return jsonify({'position': position}), 201
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except psycopg2.IntegrityError:
        return jsonify({'error': 'Cod duplicat'}), 400
    except psycopg2.DataError:
        return jsonify({'error': 'Date invalide'}), 400
    except Exception as e:
        logger.error('Position create failed (location_id=%r, company_id=%r): %s', location_id, company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/locations/<int:location_id>/positions', methods=['DELETE'])
@login_required
@logistics_required
def delete_position(location_id):
    """Delete one position under one of the caller's own locations. Body:
    {position_id}.

    Cross-tenant write guard: both the location AND the position must
    belong to the caller's own company, and the position must actually
    belong to THIS location — otherwise 404 (never leaking which check
    failed).
    """
    company_id = _user_company_id()
    location = _location_repo.get_location_for_company(location_id, company_id)
    if location is None:
        return jsonify({'error': f'location {location_id} not found'}), 404

    body = request.get_json(silent=True) or {}
    position_id = body.get('position_id')
    if not isinstance(position_id, int):
        return jsonify({'error': 'position_id is required'}), 400

    position = _position_repo.get_position_for_company(position_id, company_id)
    if position is None or position.get('location_id') != location_id:
        return jsonify({'error': f'position {position_id} not found'}), 404

    try:
        deleted = _position_repo.delete_position(position_id, company_id)
        if deleted == 0:
            return jsonify({'error': f'position {position_id} not found'}), 404
        return jsonify({'result': 'deleted'}), 200
    except Exception as e:
        logger.error('Position delete failed (position_id=%r, company_id=%r): %s', position_id, company_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
