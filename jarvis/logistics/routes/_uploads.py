"""Shared Spaces-upload helper for the logistics file routes (documents, photos,
damage photos). Keeps the storage-key convention, the size cap, and the
orphan-cleanup in ONE place so each route can't drift on the security guards.
"""
import logging
import uuid

from werkzeug.utils import secure_filename

from core.services import spaces_service

logger = logging.getLogger('jarvis.logistics')

# Cap uploads so an authenticated user can't exhaust worker memory / abuse storage.
_MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15MB


class SpacesDisabled(Exception):
    """File storage isn't configured — the caller should fall back / 400."""


class UploadTooLarge(Exception):
    """The uploaded file exceeds `_MAX_UPLOAD_BYTES` — the caller should 413."""


def store_upload(file, vehicle_id: int):
    """Store a Werkzeug FileStorage in Spaces under this module's prefix.

    Returns `(key, size)`. The key is server-built
    `logistics/vehicles/<id>/<uuid>-<secure_name>` (never caller-controlled, so
    it can't point outside the module's namespace). Raises `SpacesDisabled` when
    storage is off and `UploadTooLarge` past the cap (nothing is uploaded then).
    """
    if not spaces_service.is_enabled():
        raise SpacesDisabled()
    filename = secure_filename(file.filename or 'file')
    key = f'logistics/vehicles/{vehicle_id}/{uuid.uuid4().hex}-{filename}'
    data = file.read()
    if len(data) > _MAX_UPLOAD_BYTES:
        raise UploadTooLarge()
    spaces_service.upload(data, key, getattr(file, 'mimetype', None) or 'application/octet-stream')
    return key, len(data)


def cleanup_key(key: str) -> None:
    """Best-effort delete of a just-uploaded object whose DB row failed to save
    (orphan guard). Never raises."""
    try:
        spaces_service.delete(key)
    except Exception:
        logger.error('Failed to clean orphaned Spaces object %s', key, exc_info=True)
