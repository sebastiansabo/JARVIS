"""Fișa → Documente: upload/link + delete the logistics-own documents on a vehicle.

Own-company only (mirrors routes/costs.py / routes/tasks.py). UPLOAD MODE (a
multipart `file` part) stores the file in Spaces under
`logistics/vehicles/<id>/<uuid>-<name>` and is orphan-safe (deletes the object if
the DB row fails). LINK MODE (JSON `file_url`) stores an external link. Spaces must
be enabled for upload mode; link mode always works.
"""
import logging
import uuid
from urllib.parse import urlparse

from flask import request, jsonify
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from logistics import logistics_bp
from logistics.repositories.document_repository import LogisticsDocumentRepository
from core.services import spaces_service
from .vehicles import _user_company_id, logistics_required, _vehicle_repo

logger = logging.getLogger('jarvis.logistics')

# Cap uploads (mirrors carpark/routes/documents.py's _MAX_UPLOAD_BYTES) so an
# authenticated user can't exhaust worker memory / abuse storage with a huge file.
_MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15MB

_doc_repo = LogisticsDocumentRepository()


@logistics_bp.route('/api/logistics/vehicles/<int:vehicle_id>/documents', methods=['POST'])
@login_required
@logistics_required
def upload_vehicle_document(vehicle_id):
    """Add a document to a vehicle — multipart `file` (→ Spaces) or JSON
    `file_url` (external link). Own-company only."""
    vehicle = _vehicle_repo.get_vehicle_by_id(vehicle_id)
    if vehicle is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or vehicle.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403

    uploaded = request.files.get('file') if request.files else None
    if uploaded is not None:
        if not spaces_service.is_enabled():
            return jsonify({'error': 'Stocarea de fișiere nu este configurată'}), 400
        document_type = request.form.get('document_type')
        if not document_type:
            return jsonify({'error': 'document_type is required'}), 400
        too_big = jsonify({'error': f'Fișier prea mare (max {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB)'}), 413
        if request.content_length and request.content_length > _MAX_UPLOAD_BYTES + 1024 * 1024:
            return too_big  # reject early before buffering an oversized body
        filename = secure_filename(uploaded.filename or 'document')
        key = f'logistics/vehicles/{vehicle_id}/{uuid.uuid4().hex}-{filename}'
        data = uploaded.read()
        if len(data) > _MAX_UPLOAD_BYTES:
            return too_big  # backstop (nothing uploaded yet → no orphan)
        spaces_service.upload(data, key, uploaded.mimetype or 'application/octet-stream')
        try:
            doc = _doc_repo.create({
                'vehicle_id': vehicle_id, 'company_id': caller,
                'document_type': document_type, 'title': request.form.get('title'),
                'file_url': key, 'mime_type': uploaded.mimetype, 'file_size': len(data),
                'uploaded_by': getattr(current_user, 'id', None),
                'expires_on': request.form.get('expires_on') or None,
            })
        except Exception as e:
            # Orphan guard: the object is in Spaces but the row failed — remove it.
            try:
                spaces_service.delete(key)
            except Exception:
                logger.error('Failed to clean orphaned Spaces object %s', key, exc_info=True)
            logger.error('Document upload create failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
            return jsonify({'error': 'Internal error'}), 500
        return jsonify({'document': doc}), 201

    body = request.get_json(silent=True) or {}
    if not body.get('document_type'):
        return jsonify({'error': 'document_type is required'}), 400
    # Link mode must be an absolute external http(s) URL — NEVER a bare storage
    # key. A key here would otherwise be presigned (arbitrary private-object read)
    # and deletable (arbitrary-object delete). Server keys come from upload mode.
    parsed = urlparse(body.get('file_url') or '')
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        return jsonify({'error': 'file_url trebuie să fie un link http(s) absolut'}), 400
    try:
        doc = _doc_repo.create({
            'vehicle_id': vehicle_id, 'company_id': caller,
            'document_type': body.get('document_type'), 'title': body.get('title'),
            'file_url': body.get('file_url'), 'mime_type': body.get('mime_type'),
            'uploaded_by': getattr(current_user, 'id', None),
            'expires_on': body.get('expires_on'),
        })
        return jsonify({'document': doc}), 201
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        logger.error('Document link create failed (vehicle_id=%s): %s', vehicle_id, e, exc_info=True)
        return jsonify({'error': 'Internal error'}), 500


@logistics_bp.route('/api/logistics/documents/<int:doc_id>', methods=['DELETE'])
@login_required
@logistics_required
def delete_vehicle_document(doc_id):
    """Delete a logistics document — only by a caller in the document's own
    company. A Spaces-stored object is best-effort removed too."""
    doc = _doc_repo.get_by_id(doc_id)
    if doc is None:
        return jsonify({'error': 'Not found'}), 404
    caller = _user_company_id()
    if caller is None or doc.get('company_id') != caller:
        return jsonify({'error': 'Forbidden'}), 403
    file_url = doc.get('file_url')
    _doc_repo.delete(doc_id)
    # Only ever delete a Spaces object this module created (under its own
    # prefix) — never an arbitrary key that somehow reached the column.
    if file_url and file_url.startswith('logistics/'):
        try:
            spaces_service.delete(file_url)
        except Exception:
            logger.error('Failed to delete Spaces object %s', file_url, exc_info=True)
    return jsonify({'deleted': doc_id}), 200
