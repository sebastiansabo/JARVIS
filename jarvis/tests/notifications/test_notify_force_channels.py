"""`force_channels` threading through the notify fan-out.

`notify_users`/`notify_with_push` gain a `force_channels` kwarg (set/iterable
subset of {'in_app','push','email','sms'}, default None). For each surface
named in it, that surface bypasses the per-user preference gate entirely
(still goes to `user_ids`); surfaces not named behave exactly as before.

DB-free: patches `notify._repo.create_bulk`, `push_service.send_push_to_users`,
`UserNotificationPreferenceRepository.preference_filter`/`get_contacts`,
`notification_service.send_email`, and `sms_service.send_sms_to_users`.
"""
import os

os.environ.setdefault('DATABASE_URL', 'postgresql://localhost/defaultdb')

from unittest.mock import MagicMock

import core.notifications.notify as notify
import core.notifications.push_service as push_service
import core.notifications.sms_service as sms_service
import core.services.notification_service as notification_service
from core.notifications.repositories import UserNotificationPreferenceRepository


def _patch_pref_filter(monkeypatch, returns):
    mock = MagicMock(return_value=returns)
    monkeypatch.setattr(UserNotificationPreferenceRepository, 'preference_filter', mock)
    return mock


def _patch_contacts(monkeypatch, returns):
    mock = MagicMock(return_value=returns)
    monkeypatch.setattr(UserNotificationPreferenceRepository, 'get_contacts', mock)
    return mock


def _patch_send_email(monkeypatch):
    mock = MagicMock(return_value=(True, 'ok'))
    monkeypatch.setattr(notification_service, 'send_email', mock)
    return mock


def _patch_create_bulk(monkeypatch):
    mock = MagicMock(return_value=[])
    monkeypatch.setattr(notify._repo, 'create_bulk', mock)
    return mock


def _patch_send_sms(monkeypatch):
    mock = MagicMock()
    monkeypatch.setattr(sms_service, 'send_sms_to_users', mock)
    return mock


def _patch_push(monkeypatch):
    mock = MagicMock()
    monkeypatch.setattr(push_service, 'send_push_to_users', mock)
    return mock


def test_forced_email_bypasses_optout(monkeypatch):
    _patch_pref_filter(monkeypatch, returns=[])           # user opted out of everything
    _patch_contacts(monkeypatch, {1: {'email': 'a@x.ro'}})
    send = _patch_send_email(monkeypatch)
    notify.notify_users([1], 'T', message='B', category='chat', force_channels={'email'})
    assert send.call_count == 1 and send.call_args[0][0] == 'a@x.ro'


def test_nonforced_email_respects_optout(monkeypatch):
    _patch_pref_filter(monkeypatch, returns=[])
    send = _patch_send_email(monkeypatch)
    notify.notify_users([1], 'T', message='B', category='chat')   # force_channels=None
    assert send.call_count == 0


def test_forced_in_app_inserts_for_optout(monkeypatch):
    _patch_pref_filter(monkeypatch, returns=[])           # in-app off for this user
    bulk = _patch_create_bulk(monkeypatch)
    notify.notify_users([1], 'T', message='B', category='chat', force_channels={'in_app'})
    assert 1 in bulk.call_args.kwargs['user_ids']


def test_forced_sms_passes_bypass_rules(monkeypatch):
    sms = _patch_send_sms(monkeypatch)
    notify.notify_users([1], 'T', message='B', category='chat', force_channels={'sms'})
    assert sms.call_args.kwargs.get('bypass_rules') is True


def test_forced_push_passes_force_true(monkeypatch):
    push = _patch_push(monkeypatch)
    notify.notify_with_push([1], 'T', message='B', category='chat', force_channels={'push'})
    assert push.call_args.kwargs.get('force') is True
