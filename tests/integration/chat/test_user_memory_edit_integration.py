"""Verify that profile edits change the saved memory used in later prompts."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from apps.shared.core.auth import get_current_user
from apps.shared.core.exception_handlers import register_exception_handlers
from apps.shared.infra.db.models import UserMemoryItem
from apps.shared.infra.db.session import get_db
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.user_memory.domain import content_hash
from apps.tenant_app_service.user_memory.router import router
from apps.tenant_app_service.user_memory.services import UserMemoryService


@pytest.mark.asyncio
async def test_profile_memory_edit_is_scoped_and_changes_the_prompt(pg_async_db_session, sample_tenant_user_thread):
    db = pg_async_db_session
    thread, tenant_id, user_id = sample_tenant_user_thread
    original = "Use imperial units"
    corrected = "Use metric units"
    existing = "Use concise labels"
    memory = UserMemoryItem(
        tenant_id=tenant_id,
        user_id=user_id,
        kind="preference",
        content=original,
        content_hash=content_hash(original),
        confidence=0.9,
        structured={"entities": ["imperial units"]},
        source={"thread_id": thread.id},
    )
    db.add_all(
        [
            memory,
            UserMemoryItem(
                tenant_id=tenant_id,
                user_id=user_id,
                kind="preference",
                content=existing,
                content_hash=content_hash(existing),
                confidence=0.9,
            ),
        ]
    )
    await db.flush()
    path = f"/auth/profile/memories/{memory.id}"
    owner = UserDTO(
        id=user_id,
        tenant_id=tenant_id,
        tenant_name="Test tenant",
        username=f"test_{uuid4().hex}",
        role="member",
    )
    actor = owner

    async def current_user():
        return actor

    async def test_db():
        yield db

    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides.update({get_current_user: current_user, get_db: test_db})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for update in ({"id": user_id + 1}, {"tenant_id": tenant_id + 1}):
            actor = owner.model_copy(update=update)
            assert (await client.patch(path, json={"content": corrected})).status_code == 404

        actor = owner
        assert (await client.patch(path, json={"content": " \n "})).status_code == 422
        assert (await client.patch(path, json={"content": existing.lower()})).status_code == 409
        assert memory.content == original
        response = await client.patch(path, json={"content": f" {corrected} "})
        assert response.status_code == 200
        payload = response.json()
        assert payload["content"] == corrected
        assert payload["kind"] == "preference"
        assert payload["source"] == {"thread_id": thread.id, "user_corrected": True}
        assert payload["structured"] is None

        await db.refresh(memory)
        assert memory.content_hash == content_hash(corrected)
        replaced = await db.scalar(
            select(UserMemoryItem).where(
                UserMemoryItem.tenant_id == tenant_id,
                UserMemoryItem.user_id == user_id,
                UserMemoryItem.content_hash == content_hash(original),
                UserMemoryItem.status == "superseded",
            )
        )
        assert replaced is not None and replaced.content == ""
        assert replaced.source is None and replaced.structured is None
        repeated = await client.patch(path, json={"content": corrected})
        assert repeated.json() == payload
        markdown = await UserMemoryService(db, tenant_id).render_prompt_markdown(user_id)
        assert corrected in markdown
        assert original not in markdown

        assert (await client.delete(path)).status_code == 204
        await db.refresh(memory)
        assert memory.status == "deleted" and memory.content_hash == content_hash(corrected)
        assert memory.content == "" and memory.structured is None and memory.source is None
        assert (await client.patch(path, json={"content": original})).status_code == 404
