"""Collection ACL enforcement for document reparse / reindex entry points."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.domain.types import ABAC_ACTION_WRITE, RESOURCE_TYPE_DOCUMENT
from apps.shared.common.exceptions import AuthorizationError
from apps.shared.document.service import DocumentService
from apps.shared.infra.db.models import ResourceIndex, User
from tests.helpers.document_fixtures import create_document, create_document_collection, create_tenant_user
from tests.unit.document.test_document_service_authz import seed_collection_owner_policies


@pytest.mark.asyncio
async def test_queue_document_reparse_denied_without_collection_write(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="reparse-t1", username="rep-owner")
    await seed_collection_owner_policies(async_db_session, tenant.id, base_id=9400)

    other = User(username="rep-other", email=None, hashed_password="hashed", role="member", tenant_id=tenant.id)
    async_db_session.add(other)
    await async_db_session.commit()
    await async_db_session.refresh(other)

    collection = await create_document_collection(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="Private",
    )
    document = await create_document(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        collection_id=collection.id,
        filename="secret.pdf",
        file_hash="hash-secret",
    )
    parsed_at = datetime.now(timezone.utc)
    async_db_session.add(
        ResourceIndex(
            tenant_id=tenant.id,
            resource_type=RESOURCE_TYPE_DOCUMENT,
            resource_id=document.id,
            owner_id=owner.id,
            parent_id=collection.id,
            tokenized_content=document.filename,
            raw_content={"storage_uri": f"tenant_{tenant.id}/docs/{document.id}/blocks.json"},
            parsed_at=parsed_at,
        )
    )
    await async_db_session.commit()

    file_storage = MagicMock()
    service = DocumentService(tenant.id, async_db_session, file_storage)

    with patch(
        "apps.shared.document.service.DocumentParsePipeline.queue_document_reparse",
        new_callable=AsyncMock,
    ) as mock_reparse:
        with pytest.raises(AuthorizationError):
            await service.queue_document_reparse(
                document.id,
                ActorContext(tenant_id=tenant.id, user_id=other.id, user_role="member"),
                triggered_by="api",
            )
        mock_reparse.assert_not_awaited()

    row = (
        await async_db_session.execute(
            select(ResourceIndex).where(
                ResourceIndex.tenant_id == tenant.id,
                ResourceIndex.resource_id == document.id,
            )
        )
    ).scalar_one()
    assert row.raw_content == {"storage_uri": f"tenant_{tenant.id}/docs/{document.id}/blocks.json"}
    assert row.parsed_at is not None


@pytest.mark.asyncio
async def test_queue_document_reindex_denied_for_non_owner_member(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="reparse-t2", username="rep-owner2")
    await seed_collection_owner_policies(async_db_session, tenant.id, base_id=9410)

    other = User(username="rep-stranger", email=None, hashed_password="hashed", role="member", tenant_id=tenant.id)
    async_db_session.add(other)
    await async_db_session.commit()
    await async_db_session.refresh(other)

    collection = await create_document_collection(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="Locked",
    )
    document = await create_document(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        collection_id=collection.id,
        filename="locked.pdf",
        file_hash="hash-locked",
    )
    async_db_session.add(
        ResourceIndex(
            tenant_id=tenant.id,
            resource_type=RESOURCE_TYPE_DOCUMENT,
            resource_id=document.id,
            owner_id=owner.id,
            parent_id=collection.id,
            tokenized_content=document.filename,
            raw_content={"storage_uri": f"tenant_{tenant.id}/docs/{document.id}/blocks.json"},
            parsed_at=datetime.now(timezone.utc),
        )
    )
    await async_db_session.commit()

    service = DocumentService(tenant.id, async_db_session, MagicMock())
    with pytest.raises(AuthorizationError):
        await service.queue_document_reindex(
            document.id,
            ActorContext(tenant_id=tenant.id, user_id=other.id, user_role="member"),
        )


@pytest.mark.asyncio
async def test_queue_document_reparse_allowed_for_collection_owner(async_db_session):
    tenant, owner = await create_tenant_user(async_db_session, tenant_name="reparse-t3", username="rep-owner3")
    await seed_collection_owner_policies(async_db_session, tenant.id, base_id=9420)

    collection = await create_document_collection(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="Mine",
    )
    document = await create_document(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        collection_id=collection.id,
        filename="mine.pdf",
        file_hash="hash-mine",
    )

    service = DocumentService(tenant.id, async_db_session, MagicMock())
    owner_actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role="member")

    with (
        patch(
            "apps.shared.document.service.require_collection_access",
            new_callable=AsyncMock,
        ) as mock_access,
        patch(
            "apps.shared.document.service.DocumentParsePipeline.queue_document_reparse",
            new_callable=AsyncMock,
        ) as mock_reparse,
    ):
        await service.queue_document_reparse(document.id, owner_actor, triggered_by="api")
        mock_reparse.assert_awaited_once_with(document.id, triggered_by="api")

    mock_access.assert_awaited_once()
    call_kwargs = mock_access.await_args.kwargs
    assert call_kwargs["collection_id"] == collection.id
    assert call_kwargs["action"] == ABAC_ACTION_WRITE
    assert call_kwargs["actor"] == owner_actor