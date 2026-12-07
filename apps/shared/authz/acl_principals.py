"""ACL principal match helpers for SQL grant evaluation."""

from __future__ import annotations

from sqlalchemy import and_, or_
from sqlalchemy.sql.elements import ColumnElement

from apps.shared.common.domain.types import (
    ACL_PRINCIPAL_ROLE,
    ACL_PRINCIPAL_TENANT,
    ACL_PRINCIPAL_USER,
    acl_tenant_principal_id,
)
from apps.shared.infra.db.models import AclGrant


def sqlalchemy_acl_principal_match_filters(
    *,
    tenant_id: int,
    user_id: int,
    user_role: str | None,
) -> list[ColumnElement[bool]]:
    """SQL filters matching ACL grants that apply to the current actor."""
    filters: list[ColumnElement[bool]] = [
        and_(
            AclGrant.principal_type == ACL_PRINCIPAL_USER,
            AclGrant.principal_id == str(user_id),
        ),
        and_(
            AclGrant.principal_type == ACL_PRINCIPAL_TENANT,
            AclGrant.principal_id == acl_tenant_principal_id(tenant_id),
        ),
    ]
    if user_role:
        filters.append(
            and_(
                AclGrant.principal_type == ACL_PRINCIPAL_ROLE,
                AclGrant.principal_id == user_role,
            )
        )
    return filters


def sqlalchemy_acl_principal_match_or_filters(
    *,
    tenant_id: int,
    user_id: int,
    user_role: str | None,
) -> ColumnElement[bool]:
    """Single OR expression matching grants for the current actor."""
    filters = sqlalchemy_acl_principal_match_filters(
        tenant_id=tenant_id,
        user_id=user_id,
        user_role=user_role,
    )
    return or_(*filters)
