"""Shared collection-level authorization helpers for the document module."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from apps.shared.authz.authz_query_builder import (
    AuthzSqlFilter,
    build_unified_resource_filter,
    evaluate_resource_action,
)
from apps.shared.authz.ta_permissions import TenantAppPermissions
from apps.shared.authz.ta_rbac import role_has_permission
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.domain.types import (
    RESOURCE_TYPE_DOCUMENT_COLLECTION,
    AbacAction,
)
from apps.shared.common.exceptions import AuthorizationError, ResourceNotFoundError
from apps.shared.document.adapters import db_collection_to_domain
from apps.shared.document.domain import DocumentCollectionDomain
from apps.shared.document.repository import DocumentCollectionRepository
from apps.shared.infra.db.models import Document, DocumentCollection, ResourceIndex


@dataclass(frozen=True)
class DocumentAccessScope:
    deny_all: bool
    allow_all: bool
    document_filter: ColumnElement[bool] | None
    index_parent_filter: ColumnElement[bool] | None


async def has_collections_manage_permission(*, db_session: AsyncSession, actor: ActorContext) -> bool:
    return await role_has_permission(
        db=db_session,
        tenant_id=actor.tenant_id,
        role_key=actor.user_role,
        permission=TenantAppPermissions.DOCUMENTS_MANAGE,
    )


async def build_collection_auth_scope(
    *,
    db_session: AsyncSession,
    tenant_id: int,
    actor: ActorContext,
    action: AbacAction,
) -> AuthzSqlFilter:
    has_manage = await has_collections_manage_permission(db_session=db_session, actor=actor)
    return await build_unified_resource_filter(
        db_session=db_session,
        tenant_id=tenant_id,
        user_id=actor.user_id,
        user_role=actor.user_role,
        resource_type=RESOURCE_TYPE_DOCUMENT_COLLECTION,
        action=action,
        resource_model=DocumentCollection,
        has_manage_permission=has_manage,
    )


async def build_document_access_scope(
    *,
    db_session: AsyncSession,
    tenant_id: int,
    actor: ActorContext,
    action: AbacAction,
) -> DocumentAccessScope:
    """Resolve which documents are visible based on collection-level authz."""
    scope = await build_collection_auth_scope(
        db_session=db_session,
        tenant_id=tenant_id,
        actor=actor,
        action=action,
    )
    if scope.deny_all:
        return DocumentAccessScope(
            deny_all=True,
            allow_all=False,
            document_filter=None,
            index_parent_filter=None,
        )
    if scope.allow_all:
        return DocumentAccessScope(
            deny_all=False,
            allow_all=True,
            document_filter=None,
            index_parent_filter=None,
        )

    allowed_collections = (
        select(DocumentCollection.id)
        .where(
            DocumentCollection.tenant_id == tenant_id,
            scope.clause,
        )
        .scalar_subquery()
    )
    document_filter = Document.collection_id.in_(allowed_collections)
    index_parent_filter = ResourceIndex.parent_id.in_(allowed_collections)
    return DocumentAccessScope(
        deny_all=False,
        allow_all=False,
        document_filter=document_filter,
        index_parent_filter=index_parent_filter,
    )


async def _load_collection_domain(
    db_session: AsyncSession,
    tenant_id: int,
    collection_id: int,
) -> DocumentCollectionDomain | None:
    repo = DocumentCollectionRepository(db_session)
    record = await repo.get_by_id_and_tenant(collection_id, tenant_id)
    if record is None:
        return None
    count = await repo.count_documents_in_collection(collection_id, tenant_id)
    return db_collection_to_domain(record, document_count=count)


async def require_collection_access(
    *,
    db_session: AsyncSession,
    tenant_id: int,
    collection_id: int,
    actor: ActorContext,
    action: AbacAction,
) -> DocumentCollectionDomain:
    collection = await _load_collection_domain(db_session, tenant_id, collection_id)
    if collection is None:
        raise ResourceNotFoundError(f"Document collection {collection_id} not found")

    has_manage = await has_collections_manage_permission(db_session=db_session, actor=actor)
    allowed = await evaluate_resource_action(
        db_session=db_session,
        tenant_id=tenant_id,
        user_id=actor.user_id,
        user_role=actor.user_role,
        resource_type=RESOURCE_TYPE_DOCUMENT_COLLECTION,
        resource_id=collection.id,
        resource_owner_id=collection.owner_id,
        action=action,
        has_manage_permission=has_manage,
    )
    if not allowed:
        raise AuthorizationError("无权访问该文档集合")
    return collection


async def require_document_access(
    *,
    db_session: AsyncSession,
    tenant_id: int,
    document_id: int,
    actor: ActorContext,
    action: AbacAction,
) -> int:
    """Ensure the actor can access a document via its collection."""
    stmt = select(Document.collection_id).where(
        Document.tenant_id == tenant_id,
        Document.id == document_id,
    )
    collection_id = await db_session.scalar(stmt)
    if collection_id is None:
        raise ResourceNotFoundError(f"Document {document_id} not found")
    await require_collection_access(
        db_session=db_session,
        tenant_id=tenant_id,
        collection_id=collection_id,
        actor=actor,
        action=action,
    )
    return collection_id
