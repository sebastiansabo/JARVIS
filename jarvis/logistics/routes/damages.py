"""Fișă → Daune: add/delete structured damage records on a vehicle.

Own-company only. A damage is `{zone, description, severity}` plus an optional
photo (multipart `file` → Spaces via the shared `_uploads` helper).
"""
import logging

from flask import request, jsonify
from flask_login import login_required, current_user

from logistics import logistics_bp
from logistics.repositories.damage_repository import CLAIM_SENT, DamageRepository
from logistics.repositories.history_repository import HistoryRepository
from core.services import spaces_service
from .vehicles import _user_company_id, logistics_required, _vehicle_repo
from ._uploads import store_upload, cleanup_key, SpacesDisabled, UploadTooLarge

logger = logging.getLogger('jarvis.logistics')

_damage_repo = DamageRepository()
_history_repo = HistoryRepository()


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/damages', methods=['POST'])
@login_required
@logistics_required
def create_vehicle_damage(vehicle_id):
    """Add a damage record (own-company). Form: `zone, description?, severity?`
    + optional multipart `file` photo."""
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or vehicle.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403

    zone = request.form.get('zone')
    description = request.form.get('description')
    if not (zone or description):
        return jsonify({'error': 'zone sau descriere este necesară'}), 400

    photo_url = None
    uploaded = request.files.get('file') if request.files else None
    if uploaded is not None:
        try:
            photo_url, _ = store_upload(uploaded, vehicle_id)
        except SpacesDisabled:
            return jsonify({'error': 'Stocarea de fișiere nu este configurată'}), 400
        except UploadTooLarge:
            return jsonify({'error': 'Fișier prea mare (max 15 MB)'}), 413

    # Flux 01: the reception dialog records a 'Daună CMR' damage; any other
    # caller defaults to 'Altă daună' (DAMAGE_FIELDS/schema default).
    source = request.form.get('source') if request.form else None
    damage_data = {
        'vehicle_id': vehicle_id, 'company_id': caller, 'zone': zone,
        'description': description, 'severity': request.form.get('severity'),
        'photo_url': photo_url, 'created_by': getattr(current_user, 'id', None),
    }
    if source:
        damage_data['source'] = source
    try:
        damage = _damage_repo.create(damage_data)
    except Exception as e:
        if photo_url:
            cleanup_key(photo_url)
        logger.error('Damage create failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
    return jsonify({'damage': damage}), 201


@logistics_bp.route('/api/logistics/damages/<int:damage_id>/claim', methods=['PATCH'])
@login_required
@logistics_required
def update_damage_claim(damage_id):
    """Track the importer claim on a CMR damage (R8): update claim_status /
    claim_notes, stamping claim_sent_at when the claim is marked sent. Records
    a `damage_claim_updated` history row. Own-company only. The claim lifecycle
    never affects readiness."""
    damage = _damage_repo.get_by_id(damage_id)
    if damage is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or damage.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403

    body = request.get_json(silent=True) or {}
    claim_status = body.get('claim_status')
    claim_notes = body.get('claim_notes')
    if claim_status is None and claim_notes is None:
        return jsonify({'error': 'claim_status sau claim_notes este necesar'}), 400

    set_sent_at = claim_status == CLAIM_SENT and damage.get('claim_sent_at') is None
    try:
        updated = _damage_repo.update_claim(
            damage_id, claim_status=claim_status, claim_notes=claim_notes, set_sent_at=set_sent_at,
        )
        _history_repo.record_history(
            damage['vehicle_id'], 'damage_claim_updated',
            {'claim_status': damage.get('claim_status')},
            {'claim_status': updated.get('claim_status'), 'claim_notes': updated.get('claim_notes')},
            actor=getattr(current_user, 'name', None) or getattr(current_user, 'email', None),
            company_id=caller,
        )
    except Exception as e:
        logger.error('Damage claim update failed (damage_id=%s): %s', damage_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
    return jsonify({'damage': updated}), 200


@logistics_bp.route('/api/logistics/damages/<int:damage_id>', methods=['DELETE'])
@login_required
@logistics_required
def delete_vehicle_damage(damage_id):
    """Delete a damage record — only by a caller in its own company."""
    damage = _damage_repo.get_by_id(damage_id)
    if damage is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or damage.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403
    photo_url = damage.get('photo_url')
    _damage_repo.delete(damage_id)
    if photo_url and photo_url.startswith('logistics/'):
        try:
            spaces_service.delete(photo_url)
        except Exception:
            logger.error('Failed to delete Spaces object %s', photo_url, exc_info=True)
    return jsonify({'deleted': damage_id}), 200
