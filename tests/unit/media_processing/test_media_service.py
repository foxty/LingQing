from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.infra.db.models import Base, ChatThread, MediaAsset, Tenant, User
from apps.shared.infra.storage.local_object_store import LocalObjectStore
from apps.shared.media_processing import cleanup, service
from apps.shared.media_processing.authorized_ref import AuthorizedMediaRef
from apps.shared.media_processing.domain import MediaProcessingError
from apps.shared.media_processing.pipeline import ProcessingPipeline
from apps.shared.media_processing.service import MediaProcessingService

_TENANT = 7
_USER = 8
_DATA = b"synthetic upload"


@pytest_asyncio.fixture
async def media_db(monkeypatch, tmp_path):
    engine = create_async_engine("sqlite+aiosqlite://")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        tables = [model.__table__ for model in (Tenant, User, ChatThread, MediaAsset)]
        await conn.run_sync(lambda sync_conn: Base.metadata.create_all(sync_conn, tables=tables))

    sessionmaker = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    thread_id = f"test_{uuid4()}"
    other_thread = f"test_{uuid4()}"

    @asynccontextmanager
    async def session():
        async with sessionmaker.begin() as db:
            yield db

    async with session() as db:
        db.add(Tenant(id=_TENANT, name=f"test_{uuid4()}"))
        await db.flush()
        db.add(User(id=_USER, tenant_id=_TENANT, username=f"test_{uuid4()}", hashed_password="none", role="user"))
        await db.flush()
        db.add_all(
            ChatThread(id=identifier, tenant_id=_TENANT, user_id=_USER, agent_id=11)
            for identifier in (thread_id, other_thread)
        )

    monkeypatch.setattr(service, "app_db_session", session)
    monkeypatch.setattr(cleanup, "app_db_session", session)
    yield session, LocalObjectStore(data_root=str(tmp_path)), thread_id, other_thread
    await engine.dispose()


async def _ingest(session, storage, thread_id, *, filename="sample.txt", data=_DATA):
    async with session() as db:
        staged = await MediaProcessingService(db, storage=storage).stage_upload(
            _TENANT, thread_id, _USER, filename, data
        )
        media_id = staged.id
    async with session() as db:
        return await MediaProcessingService(db, storage=storage).finish_upload(_TENANT, thread_id, media_id, data)


@pytest.mark.asyncio
async def test_ingest_is_ready_without_parser_and_scoped_to_tenant_and_thread(media_db):
    session, storage, thread_id, other_thread = media_db
    asset = await _ingest(session, storage, thread_id)
    assert asset.processing_status == "pending"
    assert asset.artifact is None
    assert asset.storage_ref == f"tenants/t{_TENANT}/media/chat/threads/{thread_id}/{asset.id}/original.txt"
    async with session() as db:
        svc = MediaProcessingService(db, storage=storage)
        live = await svc.get(_TENANT, thread_id, asset.id)
        assert await svc.read(live) == _DATA
        assert await svc.get(_TENANT, other_thread, asset.id) is None
        assert await svc.get(_TENANT + 1, thread_id, asset.id) is None
        with pytest.raises(ResourceNotFoundError):
            await svc.stage_upload(_TENANT + 1, thread_id, _USER, "sample.txt", _DATA)


@pytest.mark.asyncio
async def test_interrupted_upload_is_not_visible_and_janitor_deletes_written_bytes(media_db):
    session, storage, thread_id, _ = media_db
    async with session() as db:
        staged = await MediaProcessingService(db, storage=storage).stage_upload(
            _TENANT, thread_id, _USER, "sample.txt", _DATA
        )
    with pytest.raises(RuntimeError, match="test rollback"):
        async with session() as db:
            await MediaProcessingService(db, storage=storage).finish_upload(_TENANT, thread_id, staged.id, _DATA)
            raise RuntimeError("test rollback")
    assert (await storage.head(staged.storage_ref)).exists
    async with session() as db:
        svc = MediaProcessingService(db)
        assert await svc.get(_TENANT, thread_id, staged.id) is None
        with pytest.raises(ResourceNotFoundError):
            await svc.pin(_TENANT, thread_id, _USER, [staged.id], "test-message")
        (await db.get(MediaAsset, staged.id)).expires_at = datetime.now(UTC) - timedelta(minutes=1)
    assert await cleanup.cleanup_media_assets(tenant_id=_TENANT, storage=storage) == 1
    assert not (await storage.head(staged.storage_ref)).exists


@pytest.mark.asyncio
async def test_pin_validates_the_whole_set_and_cannot_reparent(media_db):
    session, storage, thread_id, other_thread = media_db
    asset = await _ingest(session, storage, thread_id)
    foreign = await _ingest(session, storage, other_thread)
    async with session() as db:
        svc = MediaProcessingService(db, storage=storage)
        with pytest.raises(ResourceNotFoundError):
            await svc.pin(_TENANT, thread_id, _USER, (asset.id, foreign.id), "test-message")
        with pytest.raises(ResourceNotFoundError):
            await svc.pin(_TENANT, thread_id, _USER + 1, (asset.id,), "test-message")
        assert (await svc.get(_TENANT, thread_id, asset.id)).pinned_message_id is None
        await svc.pin(_TENANT, thread_id, _USER, (asset.id, asset.id), "test-message")
        await svc.pin(_TENANT, thread_id, _USER, (asset.id,), "test-message")
        with pytest.raises(ValidationError, match="another message"):
            await svc.pin(_TENANT, thread_id, _USER, (asset.id,), "other-message")
        pinned = await svc.get(_TENANT, thread_id, asset.id)
        assert pinned.pinned_message_id == "test-message"
        assert pinned.expires_at is None


@pytest.mark.asyncio
async def test_cache_hit_and_failed_parse_can_retry(media_db):
    session, storage, thread_id, _ = media_db
    asset = await _ingest(session, storage, thread_id, filename="sample.pdf", data=b"%PDF-1.7\n%%EOF")
    parser = AsyncMock(side_effect=[RuntimeError("test provider failure"), "synthetic extraction"])
    pipeline = ProcessingPipeline(document_parser=parser)
    with pytest.raises(MediaProcessingError, match="retried"):
        await service.ensure_processed(
            AuthorizedMediaRef(_TENANT, thread_id, asset.id), storage=storage, pipeline=pipeline
        )
    async with session() as db:
        assert (await db.get(MediaAsset, asset.id)).processing_status == "failed"

    ref = AuthorizedMediaRef(_TENANT, thread_id, asset.id)
    result = await service.ensure_processed(ref, storage=storage, pipeline=pipeline)
    assert result.text == "synthetic extraction"
    assert await service.ensure_processed(ref, storage=storage) == result
    assert parser.await_count == 2
    async with session() as db:
        svc = MediaProcessingService(db, storage=storage)
        assert (await svc.get(_TENANT, thread_id, asset.id)).processing_status == "completed"
        assert await svc.get_artifact(_TENANT, thread_id, asset.id) == result


@pytest.mark.asyncio
async def test_image_modes_cache_separately_and_dont_parse_during_ingest(media_db):
    session, storage, thread_id, _ = media_db
    asset = await _ingest(
        session,
        storage,
        thread_id,
        filename="sample.jpg",
        data=bytes.fromhex("ff d8 ff c0 00 0b 08 00 01 00 01 01 01 11 00 ff d9"),
    )
    describe = AsyncMock(return_value="synthetic scene")
    document = AsyncMock(return_value="synthetic characters")
    pipeline = ProcessingPipeline(document_parser=document, image_describer=describe)
    ref = AuthorizedMediaRef(_TENANT, thread_id, asset.id)
    result = await service.ensure_processed(ref, storage=storage, pipeline=pipeline)
    assert result.description == "synthetic scene"
    result = await service.ensure_processed(ref, mode="ocr", storage=storage, pipeline=pipeline)
    assert result.description == "synthetic characters"
    assert document.await_args.args[-1] is True
    with pytest.raises(ValidationError, match="Processing mode"):
        await service.ensure_processed(ref, mode="audio", storage=storage, pipeline=pipeline)
    async with session() as db:
        assert set((await db.get(MediaAsset, asset.id)).artifact) == {"describe", "ocr"}


@pytest.mark.asyncio
async def test_bounded_cleanup_retries_errors_and_preserves_pins_until_thread_delete(media_db, monkeypatch):
    session, storage, thread_id, _ = media_db
    pinned = await _ingest(session, storage, thread_id)
    expired = await _ingest(session, storage, thread_id)
    missing = await _ingest(session, storage, thread_id)
    async with session() as db:
        svc = MediaProcessingService(db, storage=storage)
        await svc.pin(_TENANT, thread_id, _USER, (pinned.id,), "test-message")
        (await db.get(MediaAsset, expired.id)).expires_at = datetime.now(UTC) - timedelta(minutes=2)
        (await db.get(MediaAsset, missing.id)).expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await storage.delete(missing.storage_ref)
    async with session() as db:
        with pytest.raises(ResourceNotFoundError):
            await MediaProcessingService(db, storage=storage).pin(_TENANT, thread_id, _USER, (expired.id,), "late")

    assert await cleanup.cleanup_media_assets(tenant_id=_TENANT + 1, storage=storage) == 0
    with monkeypatch.context() as context:
        context.setattr(storage, "delete", AsyncMock(side_effect=OSError("test transient storage failure")))
        assert await cleanup.cleanup_media_assets(tenant_id=_TENANT, limit=1, storage=storage) == 0
        storage.delete.assert_awaited_once_with(expired.storage_ref)
    assert await cleanup.cleanup_media_assets(tenant_id=_TENANT, limit=1, storage=storage) == 1
    async with session() as db:
        failed = await db.get(MediaAsset, expired.id)
        assert failed.cleanup_retry_at is not None
        assert await db.get(MediaAsset, missing.id) is None
        failed.cleanup_retry_at = datetime.now(UTC) - timedelta(seconds=1)
    assert await cleanup.cleanup_media_assets(tenant_id=_TENANT, storage=storage) == 1
    assert await storage.head(expired.storage_ref) == await storage.head(missing.storage_ref)
    assert (await storage.head(pinned.storage_ref)).exists

    # Hard deletion (including eviction) signals cleanup even without a service hook.
    async with session() as db:
        await db.execute(delete(ChatThread).where(ChatThread.tenant_id == _TENANT, ChatThread.id == thread_id))
    async with session() as db:
        assert await MediaProcessingService(db, storage=storage).get(_TENANT, thread_id, pinned.id) is None
    assert await cleanup.cleanup_media_assets(tenant_id=_TENANT, storage=storage) == 1
    assert not (await storage.head(pinned.storage_ref)).exists
    assert await cleanup.cleanup_media_assets(tenant_id=_TENANT, storage=storage) == 0


@pytest.mark.asyncio
async def test_explicit_retirement_and_storage_key_scope_are_enforced(media_db):
    session, storage, thread_id, other_thread = media_db
    retired = await _ingest(session, storage, thread_id)
    surviving = await _ingest(session, storage, other_thread)
    async with session() as db:
        svc = MediaProcessingService(db, storage=storage)
        retired_row = await svc.get(_TENANT, thread_id, retired.id)
        retired_row.storage_ref = surviving.storage_ref
        with pytest.raises(ValidationError, match="storage reference"):
            await svc.read(retired_row)
        retired_row.storage_ref = retired.storage_ref
        await svc.mark_thread_deleted(_TENANT, thread_id)
    assert await cleanup.cleanup_media_assets(tenant_id=_TENANT, storage=storage) == 1
    assert not (await storage.head(retired.storage_ref)).exists
    assert (await storage.head(surviving.storage_ref)).exists
