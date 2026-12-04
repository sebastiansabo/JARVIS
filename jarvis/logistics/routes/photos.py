"""Fișă → Poze: upload/delete the logistics-own photo gallery on a vehicle.

Own-company only; multipart `file` → Spaces via the shared `_uploads` helper
(15 MB cap, orphan-safe). Delete only removes an object under the module prefix.
"""
import logging

from flask import request, jsonify
from flask_login import login_required, current_user

from logistics import logistics_bp
from logistics.repositories.damage_repository import DamageRepository
from logistics.repositories.photo_repository import PhotoRepository
from core.services import spaces_service
from .vehicles import _user_company_id, logistics_required, _vehicle_repo
from ._uploads import store_upload, cleanup_key, SpacesDisabled, UploadTooLarge

logger = logging.getLogger('jarvis.logistics')

_photo_repo = PhotoRepository()
_damage_repo = DamageRepository()


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/photos', methods=['POST'])
@login_required
@logistics_required
def upload_vehicle_photo(vehicle_id):
    """Upload a photo to a vehicle's gallery (own-company). multipart `file` +
    optional `caption`."""
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or vehicle.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403

    # Optional link to a damage record (Flux 01: overview/detail photos for a
    # CMR damage recorded at reception). Validated BEFORE the upload (fail-fast,
    # don't spend a Spaces upload on a bad id): must be a damage on THIS vehicle
    # and the caller's own company — else reject (IDOR guard), never silently
    # drop to NULL (that would hide a cross-tenant attempt).
    damage_id = request.form.get('damage_id') if request.form else None
    if damage_id not in (None, ''):
        try:
            damage_id = int(damage_id)
        except (TypeError, ValueError):
            return jsonify({'error': 'damage_id invalid'}), 400
        dmg = _damage_repo.get_by_id(damage_id)
        if dmg is None or dmg.get('vehicle_id') != vehicle_id or dmg.get('company_id') != caller:
            return jsonify({'error': 'Daună invalidă'}), 400
    else:
        damage_id = None

    uploaded = request.files.get('file') if request.files else None
    if uploaded is None:
        return jsonify({'error': 'file is required'}), 400
    try:
        key, size = store_upload(uploaded, vehicle_id)
    except SpacesDisabled:
        return jsonify({'error': 'Stocarea de fișiere nu este configurată'}), 400
    except UploadTooLarge:
        return jsonify({'error': 'Fișier prea mare (max 15 MB)'}), 413
    try:
        photo = _photo_repo.create({
            'vehicle_id': vehicle_id, 'company_id': caller, 'url': key,
            'caption': request.form.get('caption'), 'file_size': size,
            'uploaded_by': getattr(current_user, 'id', None),
            'damage_id': damage_id,
        })
    except Exception as e:
        cleanup_key(key)
        logger.error('Photo upload create failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500
    return jsonify({'photo': photo}), 201


@logistics_bp.route('/api/logistics/photos/<int:photo_id>/cover', methods=['POST'])
@login_required
@logistics_required
def set_vehicle_photo_cover(photo_id):
    """Mark this photo as the vehicle's cover (own-company). Clears any prior
    cover on the same vehicle."""
    photo = _photo_repo.get_by_id(photo_id)
    if photo is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or photo.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403
    _photo_repo.set_cover(photo_id, photo['vehicle_id'], caller)
    return jsonify({'cover': photo_id}), 200


@logistics_bp.route('/api/logistics/photos/<int:photo_id>', methods=['DELETE'])
@login_required
@logistics_required
def delete_vehicle_photo(photo_id):
    """Delete a gallery photo — only by a caller in the photo's own company."""
    photo = _photo_repo.get_by_id(photo_id)
    if photo is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or photo.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403
    url = photo.get('url')
    _photo_repo.delete(photo_id)
    if url and url.startswith('logistics/'):
        try:
            spaces_service.delete(url)
        except Exception:
            logger.error('Failed to delete Spaces object %s', url, exc_info=True)
    return jsonify({'deleted': photo_id}), 200
