"""Unit tests for document re-index queue operations."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.document.service import DocumentService


@pytest.fixture
def document_service():
    service = DocumentService(tenant_id=1, db_session=AsyncMock(), file_storage=MagicMock())
    service.document_repo = AsyncMock()
    service._resource_index_repo = AsyncMock()
    service._get_resource_index_repo = MagicMock(return_value=service._resource_index_repo)
    return service


@pytest.mark.asyncio
async def test_queue_document_reindex_marks_stale(document_service):
    document_db = MagicMock()
    document_db.status = "active"
    document_db.collection_id = 5
    document_service.document_repo.get_by_id_and_tenant.return_value = document_db
    document_service._resource_index_repo.mark_document_vector_stale.return_value = True
    document_service._resource_index_repo.get_by_resource.return_value = MagicMock()

    actor = ActorContext(tenant_id=1, user_id=7, user_role="member")
    with patch("apps.shared.document.service.require_collection_access", new_callable=AsyncMock):
        await document_service.queue_document_reindex(42, actor)

    document_service._resource_index_repo.mark_document_vector_stale.assert_awaited_once_with(1, 42)


@pytest.mark.asyncio
async def test_queue_document_reindex_requires_parsed_content(document_service):
    document_db = MagicMock()
    document_db.collection_id = 5
    document_service.document_repo.get_by_id_and_tenant.return_value = document_db
    document_service._resource_index_repo.mark_document_vector_stale.return_value = False

    actor = ActorContext(tenant_id=1, user_id=7, user_role="member")
    with (
        patch("apps.shared.document.service.require_collection_access", new_callable=AsyncMock),
        pytest.raises(ValidationError, match="parsed content"),
    ):
        await document_service.queue_document_reindex(42, actor)


@pytest.mark.asyncio
async def test_queue_document_reindex_not_found(document_service):
    document_service.document_repo.get_by_id_and_tenant.return_value = None

    with pytest.raises(ResourceNotFoundError):
        await document_service.queue_document_reindex(
            99,
            ActorContext(tenant_id=1, user_id=7, user_role="member"),
        )
