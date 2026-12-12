from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from securenexus.identity.auth import Principal


@dataclass(frozen=True)
class AclEntry:
    principal_type: Literal["user", "group"]
    principal_id: str
    effect: Literal["allow", "deny"]


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason_code: str


def _matches_principal(principal: Principal, entry: AclEntry) -> bool:
    if entry.principal_type == "user":
        return entry.principal_id == principal.user_id
    if entry.principal_type == "group":
        return entry.principal_id in principal.group_ids
    return False


def can_read(
    principal: Principal,
    doc_tenant_id: str,
    acl: Sequence[AclEntry],
    deleted: bool,
) -> Decision:
    if doc_tenant_id != principal.tenant_id:
        return Decision(False, "tenant_mismatch")

    if deleted:
        return Decision(False, "deleted")

    matched_allow = False
    for entry in acl:
        if not _matches_principal(principal, entry):
            continue
        if entry.effect == "deny":
            return Decision(False, "explicit_deny")
        if entry.effect == "allow":
            matched_allow = True

    if matched_allow:
        return Decision(True, "ok")

    return Decision(False, "no_grant")
