"""Unit tests for the forced-broadcast path in ChatService._notify_post.
DB-free: a fake repo is injected by patching the module-global _repo, and
notify_with_push is patched at its import source (core.notifications.notify)
since _notify_post imports it lazily inside the method body."""
from unittest.mock import MagicMock

import chat.services.chat_service as cs


class _FakeRepo:
    """Minimal repo double. `channel['forced_channels']` drives which path
    _notify_post takes; `active_member_ids` backs the new broadcast query,
    `members` backs the pre-existing per-branch logic."""

    def __init__(self, channel, active_member_ids=None, members=None):
        self._channel = channel
        self._active_member_ids = active_member_ids or []
        self._members = members or []
        self.active_member_ids_called_with = None
        self.get_channel_members_called = False
        self.get_active_channel_member_ids_called = False

    def get_channel(self, channel_id):
        return self._channel

    def get_active_channel_member_ids(self, channel_id):
        self.get_active_channel_member_ids_called = True
        self.active_member_ids_called_with = channel_id
        return self._active_member_ids

    def get_channel_members(self, channel_id):
        self.get_channel_members_called = True
        return self._members

    def get_post(self, post_id):
        return None


def _svc(monkeypatch, repo):
    monkeypatch.setattr(cs, '_repo', repo)
    return cs.ChatService()


def _patch_notify_with_push(monkeypatch):
    mock = MagicMock()
    monkeypatch.setattr('core.notifications.notify.notify_with_push', mock)
    return mock


def test_forced_channel_broadcasts_to_all_active_minus_author(monkeypatch):
    repo = _FakeRepo(channel={'id': 5, 'name': 'Anunturi', 'type': 'announcement',
                              'notify_mode': 'all', 'forced_channels': ['in_app', 'push', 'email', 'sms']},
                     active_member_ids=[1, 2, 3])
    push = _patch_notify_with_push(monkeypatch)
    _svc(monkeypatch, repo)._notify_post(post={'id': 9}, channel_id=5, user_id=1,
                                         content='hi', post_type='text', author_name='A', poll_data=None)
    assert push.call_count == 1
    assert set(push.call_args[0][0]) == {2, 3}                       # author (1) excluded
    assert push.call_args.kwargs['force_channels'] == {'in_app', 'push', 'email', 'sms'}


def test_forced_uses_active_member_method_not_raw_members(monkeypatch):
    # get_active_channel_member_ids used; deactivated/ghost already excluded by that query
    repo = _FakeRepo(channel={'id': 5, 'name': 'Anunturi', 'type': 'announcement',
                              'notify_mode': 'all', 'forced_channels': ['push']},
                     active_member_ids=[1, 2, 3])
    _patch_notify_with_push(monkeypatch)
    _svc(monkeypatch, repo)._notify_post(post={'id': 9}, channel_id=5, user_id=1,
                                         content='hi', post_type='text', author_name='A', poll_data=None)
    assert repo.active_member_ids_called_with == 5
    assert repo.get_channel_members_called is False


def test_mention_post_in_forced_channel_reaches_all(monkeypatch):
    # content has an @[Name](2) mention; forced path still broadcasts to all active members
    repo = _FakeRepo(channel={'id': 5, 'name': 'Anunturi', 'type': 'general',
                              'notify_mode': 'all', 'forced_channels': ['push']},
                     active_member_ids=[1, 2, 3])
    push = _patch_notify_with_push(monkeypatch)
    _svc(monkeypatch, repo)._notify_post(post={'id': 9}, channel_id=5, user_id=1,
                                         content='hey @[Bob](2)', post_type='text', author_name='A', poll_data=None)
    assert push.call_count == 1
    assert set(push.call_args[0][0]) == {2, 3}


def test_forced_overrides_mute(monkeypatch):
    repo = _FakeRepo(channel={'id': 5, 'name': 'Anunturi', 'type': 'general',
                              'notify_mode': 'mute', 'forced_channels': ['push']},
                     active_member_ids=[1, 2])
    push = _patch_notify_with_push(monkeypatch)
    _svc(monkeypatch, repo)._notify_post(post={'id': 9}, channel_id=5, user_id=1,
                                         content='hi', post_type='text', author_name='A', poll_data=None)
    assert set(push.call_args[0][0]) == {2}


def test_unforced_channel_keeps_existing_branch_logic(monkeypatch):
    repo = _FakeRepo(channel={'id': 5, 'name': 'Anunturi', 'type': 'general',
                              'notify_mode': 'all', 'forced_channels': []},
                     members=[{'user_id': 1}, {'user_id': 2}])
    push = _patch_notify_with_push(monkeypatch)
    _svc(monkeypatch, repo)._notify_post(post={'id': 9, 'parent_id': None}, channel_id=5, user_id=1,
                                         content='hi', post_type='text', author_name='A', poll_data=None)
    assert repo.get_active_channel_member_ids_called is False        # broadcast path NOT taken
    assert set(push.call_args[0][0]) == {2}                          # existing branch 4 still fires
