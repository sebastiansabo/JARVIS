"""Shared logistics Spaces-upload helper (used by documents/photos/damages).

Run: DATABASE_URL=postgresql://localhost/defaultdb venv/bin/python -m pytest
     tests/logistics/test_uploads_helper.py -v
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

import pytest  # noqa: E402

from logistics.routes import _uploads  # noqa: E402


class _FakeFile:
    def __init__(self, data, filename='f.pdf', mimetype='application/pdf'):
        self._data = data
        self.filename = filename
        self.mimetype = mimetype

    def read(self):
        return self._data


def test_store_upload_caps_size(monkeypatch):
    monkeypatch.setattr(_uploads.spaces_service, 'is_enabled', lambda: True)
    monkeypatch.setattr(_uploads, '_MAX_UPLOAD_BYTES', 16)
    with pytest.raises(_uploads.UploadTooLarge):
        _uploads.store_upload(_FakeFile(b'x' * 64), 5)


def test_store_upload_returns_prefixed_key(monkeypatch):
    monkeypatch.setattr(_uploads.spaces_service, 'is_enabled', lambda: True)
    monkeypatch.setattr(_uploads.spaces_service, 'upload', lambda data, key, ct, acl='private': key)
    key, size = _uploads.store_upload(_FakeFile(b'hello', filename='talon.pdf'), 7)
    assert key.startswith('logistics/vehicles/7/')
    assert key.endswith('talon.pdf')
    assert size == 5


def test_store_upload_raises_when_spaces_disabled(monkeypatch):
    monkeypatch.setattr(_uploads.spaces_service, 'is_enabled', lambda: False)
    with pytest.raises(_uploads.SpacesDisabled):
        _uploads.store_upload(_FakeFile(b'x'), 1)
