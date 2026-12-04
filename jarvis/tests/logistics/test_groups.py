"""GroupRepository — the four Parc role-groups (Dispo, Logistică, Vânzări,
Service) that drive notifications and who may close which step (D6, Task 1).

DB-backed (localhost/defaultdb) via the shared logistics conftest probe.
Seeds under the sentinel company_id=990002; logistics_group_members has no
FK to logistics_vehicles, so it needs its own cleanup (the shared
logistics_cleanup only cascades from vehicles).
"""
import pytest

from database import get_db, get_cursor, release_db

from .conftest import TEST_COMPANY_ID

OTHER_COMPANY_ID = 990003


@pytest.fixture
def groups_cleanup(require_real_db):
    def _wipe():
        conn = get_db()
        try:
            cur = get_cursor(conn)
            cur.execute(
                'DELETE FROM logistics_group_members WHERE company_id IN (%s, %s)',
                (TEST_COMPANY_ID, OTHER_COMPANY_ID),
            )
            conn.commit()
        finally:
            release_db(conn)

    _wipe()
    yield
    _wipe()


def test_replace_members_then_members_reflects_it(groups_cleanup):
    from logistics.repositories.group_repository import GroupRepository
    repo = GroupRepository()

    repo.replace_members(TEST_COMPANY_ID, 'Dispo', [101, 102])
    members = repo.members(TEST_COMPANY_ID, 'Dispo')
    assert {m['user_id'] for m in members} == {101, 102}

    # Replace is a full swap, not an append.
    repo.replace_members(TEST_COMPANY_ID, 'Dispo', [103])
    members = repo.members(TEST_COMPANY_ID, 'Dispo')
    assert {m['user_id'] for m in members} == {103}


def test_replace_members_is_idempotent_on_duplicates(groups_cleanup):
    from logistics.repositories.group_repository import GroupRepository
    repo = GroupRepository()

    repo.replace_members(TEST_COMPANY_ID, 'Service', [201, 201, 202])
    members = repo.members(TEST_COMPANY_ID, 'Service')
    assert {m['user_id'] for m in members} == {201, 202}


def test_is_member(groups_cleanup):
    from logistics.repositories.group_repository import GroupRepository
    repo = GroupRepository()

    repo.replace_members(TEST_COMPANY_ID, 'Logistică', [301, 302])
    assert repo.is_member(301, 'Logistică') is True
    assert repo.is_member(999, 'Logistică') is False
    # Membership is per-group: a Logistică member is not a Service member.
    assert repo.is_member(301, 'Service') is False


def test_members_scoped_by_company(groups_cleanup):
    from logistics.repositories.group_repository import GroupRepository
    repo = GroupRepository()

    repo.replace_members(TEST_COMPANY_ID, 'Vânzări', [401])
    repo.replace_members(OTHER_COMPANY_ID, 'Vânzări', [402])
    members = repo.members(TEST_COMPANY_ID, 'Vânzări')
    assert {m['user_id'] for m in members} == {401}
