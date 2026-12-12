from __future__ import annotations

import pytest

from securenexus.identity.auth import Principal
from securenexus.policy.access import AclEntry, Decision, can_read
from securenexus.policy.classification import Classification, max_classification

P = Principal("u1", "t1", frozenset({"dev"}), frozenset())


def test_default_deny() -> None:
    assert can_read(P, "t1", [], False) == Decision(False, "no_grant")


def test_group_allow() -> None:
    assert can_read(P, "t1", [AclEntry("group", "dev", "allow")], False) == Decision(True, "ok")


def test_user_allow() -> None:
    assert can_read(P, "t1", [AclEntry("user", "u1", "allow")], False) == Decision(True, "ok")


def test_explicit_deny_wins() -> None:
    acl = [AclEntry("group", "dev", "allow"), AclEntry("user", "u1", "deny")]
    assert can_read(P, "t1", acl, False) == Decision(False, "explicit_deny")


def test_group_deny_overrides_user_allow() -> None:
    acl = [AclEntry("user", "u1", "allow"), AclEntry("group", "dev", "deny")]
    assert can_read(P, "t1", acl, False) == Decision(False, "explicit_deny")


def test_other_tenant_denied_even_with_allow() -> None:
    assert can_read(P, "t2", [AclEntry("user", "u1", "allow")], False) == Decision(
        False, "tenant_mismatch"
    )


def test_tenant_mismatch_checked_before_deleted() -> None:
    assert can_read(P, "t2", [AclEntry("user", "u1", "allow")], True) == Decision(
        False, "tenant_mismatch"
    )


def test_deleted_denied() -> None:
    assert can_read(P, "t1", [AclEntry("user", "u1", "allow")], True) == Decision(False, "deleted")


def test_deleted_checked_before_explicit_deny() -> None:
    assert can_read(P, "t1", [AclEntry("user", "u1", "deny")], True) == Decision(False, "deleted")


@pytest.mark.parametrize("role", ["exec", "doc_admin", "auditor", "admin"])
def test_admin_or_exec_role_grants_nothing_by_itself(role: str) -> None:
    privileged = Principal("u9", "t1", frozenset(), frozenset({role}))
    assert can_read(privileged, "t1", [], False) == Decision(False, "no_grant")


def test_classification_values_and_rank() -> None:
    assert [c.value for c in Classification] == ["internal", "confidential", "restricted"]
    assert Classification.INTERNAL.rank == 0
    assert Classification.CONFIDENTIAL.rank == 1
    assert Classification.RESTRICTED.rank == 2


def test_max_classification() -> None:
    assert max_classification([]) is Classification.INTERNAL
    assert (
        max_classification([Classification.INTERNAL, Classification.CONFIDENTIAL])
        is Classification.CONFIDENTIAL
    )
    assert (
        max_classification(
            [Classification.CONFIDENTIAL, Classification.RESTRICTED, Classification.INTERNAL]
        )
        is Classification.RESTRICTED
    )
