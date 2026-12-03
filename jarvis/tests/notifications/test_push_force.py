"""`force` flag on `send_push_to_users`: skips the per-user push preference
gate while KEEPING the admin pipeline (kill-switch, quiet hours, rate limits).

DB-free: patches `push_service._cache.get_settings`/`get_category`,
`push_service._is_quiet_hours`, `push_service._device_repo.get_tokens_for_users`,
and `UserNotificationPreferenceRepository.preference_filter`. The device-fetch
mock is used as the "did it proceed past the gates" probe: if the pipeline
returns early, `_device_repo.get_tokens_for_users` is never reached.
"""
import os
import sys
import types

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from unittest.mock import MagicMock

import core.notifications.push_service as push_service
from core.notifications.repositories import UserNotificationPreferenceRepository

# Settings that let everything through the admin pipeline: global push on,
# quiet hours off.
_OPEN_SETTINGS = {
    'push_global_enabled': 'true',
    'push_quiet_hours_enabled': 'false',
}


def _patch_settings(monkeypatch, **overrides):
    """Patch the settings cache; defaults let the admin pipeline pass.

    Also neutralises `_is_quiet_hours` to a plain False so the quiet-hours
    check doesn't depend on wall-clock time, unless the caller overrides it
    (see `_patch_settings_quiet_hours_active`).
    """
    settings = dict(_OPEN_SETTINGS, **overrides)
    monkeypatch.setattr(push_service._cache, 'get_settings', MagicMock(return_value=settings))
    monkeypatch.setattr(push_service._cache, 'get_category', MagicMock(return_value=None))
    monkeypatch.setattr(push_service, '_is_quiet_hours', MagicMock(return_value=False))
    return settings


def _patch_settings_quiet_hours_active(monkeypatch):
    """Admin pipeline settings are otherwise open, but quiet hours are active
    for a normal-priority category (e.g. 'chat'), so push should be blocked."""
    settings = _patch_settings(monkeypatch)
    monkeypatch.setattr(push_service, '_is_quiet_hours', MagicMock(return_value=True))
    return settings


def _patch_pref_filter(monkeypatch, returns):
    """Patch the per-user preference gate to return a fixed subset."""
    mock = MagicMock(return_value=returns)
    monkeypatch.setattr(UserNotificationPreferenceRepository, 'preference_filter', mock)
    return mock


def _patch_device_fetch(monkeypatch):
    """Patch the device-token lookup; used as the 'proceeded past the gates' probe.

    The real call sits downstream of Firebase init + `from firebase_admin
    import messaging`, and firebase_admin isn't installed in the test venv, so
    also fake both: `_init_firebase` short-circuits to True, and a stub
    `firebase_admin` module (with a `messaging` attribute) is injected into
    `sys.modules` so the import succeeds. The mock returns `[]`, so
    `send_push_to_users` returns immediately after the probe is hit, before any
    real FCM object is touched.
    """
    monkeypatch.setattr(push_service, '_init_firebase', MagicMock(return_value=True))
    fake_firebase_admin = types.ModuleType('firebase_admin')
    fake_firebase_admin.messaging = types.ModuleType('firebase_admin.messaging')
    monkeypatch.setitem(sys.modules, 'firebase_admin', fake_firebase_admin)
    monkeypatch.setitem(sys.modules, 'firebase_admin.messaging', fake_firebase_admin.messaging)

    mock = MagicMock(return_value=[])
    monkeypatch.setattr(push_service._device_repo, 'get_tokens_for_users', mock)
    return mock


def test_force_skips_user_pref_filter(monkeypatch):
    # settings allow (push_global_enabled='true', quiet hours off); pref_filter would drop everyone
    _patch_settings(monkeypatch)
    pref = _patch_pref_filter(monkeypatch, returns=[])          # everyone opted out
    dev = _patch_device_fetch(monkeypatch)
    push_service.send_push_to_users([1, 2], 'T', 'B', category='chat', force=True)
    assert pref.called is False          # per-user gate skipped
    assert dev.call_args[0][0] == [1, 2]  # proceeded to send to all


def test_nonforce_applies_pref_filter(monkeypatch):
    _patch_settings(monkeypatch)
    pref = _patch_pref_filter(monkeypatch, returns=[1])
    dev = _patch_device_fetch(monkeypatch)
    push_service.send_push_to_users([1, 2], 'T', 'B', category='chat', force=False)
    assert pref.called is True
    assert dev.call_args[0][0] == [1]


def test_force_still_blocked_by_quiet_hours(monkeypatch):
    _patch_settings_quiet_hours_active(monkeypatch)            # chat = normal priority
    dev = _patch_device_fetch(monkeypatch)
    push_service.send_push_to_users([1], 'T', 'B', category='chat', force=True)
    assert dev.call_count == 0


def test_force_still_blocked_by_killswitch(monkeypatch):
    _patch_settings(monkeypatch, push_global_enabled='false')
    dev = _patch_device_fetch(monkeypatch)
    push_service.send_push_to_users([1], 'T', 'B', category='chat', force=True)
    assert dev.call_count == 0
