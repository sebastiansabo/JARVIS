"""Unit tests for ChatService.update_channel_settings — forced_channels
validation + delegation. DB-free: a fake repo is injected by patching the
module-global _repo (pattern from test_chat_direct_service.py)."""
import pytest
import chat.services.chat_service as cs


class _FakeRepo:
    def __init__(self):
        self.settings_saved = None

    def update_channel_settings(self, channel_id, settings):
        self.settings_saved = settings
        return {'id': channel_id, **settings}


def _svc(monkeypatch, repo):
    monkeypatch.setattr(cs, '_repo', repo)
    return cs.ChatService()


def test_valid_subset_delegates_to_repo(monkeypatch):
    repo = _FakeRepo()
    _svc(monkeypatch, repo).update_channel_settings(5, {'forced_channels': ['push', 'email']})
    assert repo.settings_saved['forced_channels'] == ['push', 'email']


def test_unknown_surface_rejected(monkeypatch):
    with pytest.raises(ValueError):
        _svc(monkeypatch, _FakeRepo()).update_channel_settings(5, {'forced_channels': ['push', 'telepathy']})


def test_non_list_rejected(monkeypatch):
    with pytest.raises(ValueError):
        _svc(monkeypatch, _FakeRepo()).update_channel_settings(5, {'forced_channels': 'push'})


def test_empty_list_ok(monkeypatch):
    repo = _FakeRepo()
    _svc(monkeypatch, repo).update_channel_settings(5, {'forced_channels': []})
    assert repo.settings_saved['forced_channels'] == []


def test_unhashable_element_rejected_as_value_error(monkeypatch):
    """A non-string/unhashable element (e.g. request body {"forced_channels": [{}]})
    must raise ValueError like every other invalid shape — NOT TypeError, which would
    leak past the route's `except ValueError` and surface as an HTTP 500."""
    with pytest.raises(ValueError):
        _svc(monkeypatch, _FakeRepo()).update_channel_settings(5, {'forced_channels': [{}]})
