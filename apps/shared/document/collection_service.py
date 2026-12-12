"""Document collection application service."""

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.authz.authz_query_builder import evaluate_resource_action
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.domain.types import (
    ABAC_ACTION_READ,
    ABAC_ACTION_WRITE,
    AUTHZ_ACTION_MANAGE,
    RESOURCE_TYPE_DOCUMENT_COLLECTION,
    AbacAction,
)
from apps.shared.common.exceptions import (
    DuplicateResourceError,
    ResourceNotFoundError,
    ValidationError,
)
from apps.shared.common.pagination import PaginationRequest
from apps.shared.core.base_service import TenantAwareService
from apps.shared.document.adapters import db_collection_to_domain, domain_collection_to_api
from apps.shared.document.domain import DocumentCollectionDomain
from apps.shared.document.permissions import (
    DocumentAccessScope,
    build_collection_auth_scope,
    build_document_access_scope,
    has_collections_manage_permission,
)
from apps.shared.document.permissions import (
    require_collection_access as require_collection_access_for_actor,
)
from apps.shared.document.permissions import (
    require_document_access as require_document_access_for_actor,
)
from apps.shared.document.repository import DocumentCollectionRepository
from apps.shared.document.schemas import DocumentCollectionCreate, DocumentCollectionResponse, DocumentCollectionUpdate
from apps.shared.document.sync_repository import DocumentSyncRepository
from apps.shared.infra.db.models import DocumentCollection
from apps.shared.infra.logging import get_logger

logger = get_logger(__name__)


class DocumentCollectionService(TenantAwareService):
    def __init__(self, tenant_id: int, db_session: AsyncSession):
        super().__init__(tenant_id, db_session=db_session)
        self._repo = DocumentCollectionRepository(db_session)

    async def has_collections_manage_permission(self, *, actor: ActorContext) -> bool:
        return await has_collections_manage_permission(db_session=self.db_session, actor=actor)

    async def _build_collection_auth_scope(
        self,
        *,
        actor: ActorContext,
        action: AbacAction,
    ):
        return await build_collection_auth_scope(
            db_session=self.db_session,
            tenant_id=self.tenant_id,
            actor=actor,
            action=action,
        )

    async def build_document_access_scope(self, *, actor: ActorContext, action: AbacAction) -> DocumentAccessScope:
        return await build_document_access_scope(
            db_session=self.db_session,
            tenant_id=self.tenant_id,
            actor=actor,
            action=action,
        )

    async def require_document_access(
        self,
        *,
        document_id: int,
        actor: ActorContext,
        action: AbacAction,
    ) -> int:
        return await require_document_access_for_actor(
            db_session=self.db_session,
            tenant_id=self.tenant_id,
            document_id=document_id,
            actor=actor,
            action=action,
        )

    async def require_collection_access(
        self,
        *,
        collection_id: int,
        actor: ActorContext,
        action: AbacAction,
    ) -> DocumentCollectionDomain:
        return await require_collection_access_for_actor(
            db_session=self.db_session,
            tenant_id=self.tenant_id,
            collection_id=collection_id,
            actor=actor,
            action=action,
        )

    async def _collection_capabilities(
        self,
        collection: DocumentCollectionDomain,
        actor: ActorContext,
    ) -> tuple[bool, bool]:
        has_manage = await self.has_collections_manage_permission(actor=actor)
        can_write = await evaluate_resource_action(
            db_session=self.db_session,
            tenant_id=self.tenant_id,
            user_id=actor.user_id,
            user_role=actor.user_role,
            resource_type=RESOURCE_TYPE_DOCUMENT_COLLECTION,
            resource_id=collection.id,
            resource_owner_id=collection.owner_id,
            action=ABAC_ACTION_WRITE,
            has_manage_permission=has_manage,
        )
        can_manage = await evaluate_resource_action(
            db_session=self.db_session,
            tenant_id=self.tenant_id,
            user_id=actor.user_id,
            user_role=actor.user_role,
            resource_type=RESOURCE_TYPE_DOCUMENT_COLLECTION,
            resource_id=collection.id,
            resource_owner_id=collection.owner_id,
            action=AUTHZ_ACTION_MANAGE,
            has_manage_permission=has_manage,
        )
        return can_write, can_manage

    async def _collections_to_responses(
        self,
        collections: list[DocumentCollection],
        *,
        actor: ActorContext,
    ) -> list[DocumentCollectionResponse]:
        if not collections:
            return []
        collection_ids = [c.id for c in collections]
        counts = await self._repo.count_documents_by_collection(self.tenant_id, collection_ids)
        connectors = await DocumentSyncRepository(self.db_session).map_connectors_by_collection(
            self.tenant_id,
            collection_ids,
        )
        responses: list[DocumentCollectionResponse] = []
        for c in collections:
            domain = db_collection_to_domain(c, document_count=counts.get(c.id, 0))
            can_write, can_manage = await self._collection_capabilities(domain, actor)
            connector = connectors.get(c.id)
            responses.append(
                domain_collection_to_api(
                    domain,
                    can_write=can_write,
                    can_manage=can_manage,
                    has_drive_sync=connector is not None,
                    sync_folder_name=connector.source_folder_name if connector else None,
                    sync_folder_id=connector.source_folder_id if connector else None,
                    sync_status=connector.status if connector else None,
                    last_synced_at=connector.last_synced_at.isoformat()
                    if connector and connector.last_synced_at
                    else None,
                    last_sync_error=connector.last_sync_error if connector else None,
                ),
            )
        return responses

    async def list_collections_paginated_for_actor(
        self,
        *,
        actor: ActorContext,
        page: int,
        page_size: int,
        query: str | None = None,
    ) -> tuple[list[DocumentCollectionResponse], PaginationRequest]:
        scope = await self._build_collection_auth_scope(actor=actor, action=ABAC_ACTION_READ)
        if scope.deny_all:
            return [], PaginationRequest.with_total(page=page, page_size=page_size, total=0)

        scope_clause = None if scope.allow_all else scope.clause
        total = await self._repo.count_by_tenant_filtered(
            self.tenant_id,
            scope_clause=scope_clause,
            query=query,
        )
        pagination = PaginationRequest.with_total(page=page, page_size=page_size, total=total)
        if total == 0:
            return [], pagination

        rows = await self._repo.list_by_tenant_paginated(
            self.tenant_id,
            limit=pagination.page_size,
            offset=pagination.offset,
            scope_clause=scope_clause,
            query=query,
        )
        return await self._collections_to_responses(rows, actor=actor), pagination

    async def get_collection_for_actor(self, *, collection_id: int, actor: ActorContext) -> DocumentCollectionResponse:
        collection = await self.require_collection_access(
            collection_id=collection_id,
            actor=actor,
            action=ABAC_ACTION_READ,
        )
        can_write, can_manage = await self._collection_capabilities(collection, actor)
        connector = await DocumentSyncRepository(self.db_session).get_connector_by_collection(
            self.tenant_id,
            collection_id,
        )
        return domain_collection_to_api(
            collection,
            can_write=can_write,
            can_manage=can_manage,
            has_drive_sync=connector is not None,
            sync_folder_name=connector.source_folder_name if connector else None,
            sync_folder_id=connector.source_folder_id if connector else None,
            sync_status=connector.status if connector else None,
            last_synced_at=connector.last_synced_at.isoformat() if connector and connector.last_synced_at else None,
            last_sync_error=connector.last_sync_error if connector else None,
        )

    async def create_collection(
        self,
        *,
        payload: DocumentCollectionCreate,
        actor: ActorContext,
    ) -> DocumentCollectionResponse:
        existing = await self._repo.get_by_tenant_and_name(self.tenant_id, payload.name.strip())
        if existing:
            raise DuplicateResourceError(f"Collection '{payload.name}' already exists")

        domain = DocumentCollectionDomain.create_new(
            tenant_id=self.tenant_id,
            name=payload.name,
            description=payload.description,
            owner_id=actor.user_id,
        )
        record = await self._repo.create(domain)
        logger.info("Created document collection id=%s tenant=%s", record.id, self.tenant_id)
        return domain_collection_to_api(db_collection_to_domain(record))

    async def update_collection(
        self,
        *,
        collection_id: int,
        payload: DocumentCollectionUpdate,
        actor: ActorContext,
    ) -> DocumentCollectionResponse:
        await self.require_collection_access(
            collection_id=collection_id,
            actor=actor,
            action=ABAC_ACTION_WRITE,
        )

        if payload.name:
            existing = await self._repo.get_by_tenant_and_name(self.tenant_id, payload.name.strip())
            if existing and existing.id != collection_id:
                raise DuplicateResourceError(f"Collection '{payload.name}' already exists")

        record = await self._repo.update_fields(
            collection_id,
            self.tenant_id,
            name=payload.name.strip() if payload.name else None,
            description=payload.description,
        )
        if record is None:
            raise ResourceNotFoundError(f"Document collection {collection_id} not found")

        count = await self._repo.count_documents_in_collection(collection_id, self.tenant_id)
        return domain_collection_to_api(db_collection_to_domain(record, document_count=count))

    async def delete_collection(self, *, collection_id: int, actor: ActorContext) -> None:
        await self.require_collection_access(
            collection_id=collection_id,
            actor=actor,
            action=ABAC_ACTION_WRITE,
        )
        doc_count = await self._repo.count_documents_in_collection(collection_id, self.tenant_id)
        if doc_count > 0:
            raise ValidationError("Collection is not empty; delete or move documents first")

        deleted = await self._repo.delete(collection_id, self.tenant_id)
        if not deleted:
            raise ResourceNotFoundError(f"Document collection {collection_id} not found")

    async def _get_domain(self, collection_id: int) -> DocumentCollectionDomain | None:
        record = await self._repo.get_by_id_and_tenant(collection_id, self.tenant_id)
        if record is None:
            return None
        count = await self._repo.count_documents_in_collection(collection_id, self.tenant_id)
        return db_collection_to_domain(record, document_count=count)
