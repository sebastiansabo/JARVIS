"""Parc notifications — thin wrapper over core.notifications so the logistics
flows (unmatched reception, missing car, CMR damage, short-notice request…)
notify a role-GROUP (D6) or a single user by one call, resolving group
membership through GroupRepository.

Imported as a module and called as `notifications.notify_group(...)` /
`notifications.notify_user(...)` so tests can monkeypatch `notify_users` here
without hitting the real in-app/push stack. No SQL here — membership comes
through the Task 1 repository.
"""
from typing import List, Optional

from core.notifications.notify import notify_user as _core_notify_user
from core.notifications.notify import notify_users
from logistics.repositories.group_repository import GroupRepository

_group_repo = GroupRepository()


def group_user_ids(company_id: int, group_name: str) -> List[int]:
    """The user ids in a Parc role-group for a company."""
    return [m['user_id'] for m in _group_repo.members(company_id, group_name) if m.get('user_id')]


def notify_group(company_id: int, group_name: str, title: str,
                 message: Optional[str] = None, link: Optional[str] = None,
                 category: str = 'system') -> List[int]:
    """Notify every member of a Parc role-group. Returns the user ids notified
    (empty when the group has no members — a no-op, never an error)."""
    user_ids = group_user_ids(company_id, group_name)
    if user_ids:
        notify_users(user_ids, title, message=message, link=link, category=category)
    return user_ids


def notify_user(user_id: int, title: str, message: Optional[str] = None,
                link: Optional[str] = None, category: str = 'system'):
    """Notify a single user (e.g. the sales advisor for a VIN)."""
    return _core_notify_user(user_id, title, message=message, link=link, category=category)
