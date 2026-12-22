"""Integration tests for report agent tools."""

import json
from pathlib import Path

import pytest
from sqlalchemy import select

from apps.config import EnvConfig
from apps.shared.common.exceptions import AuthorizationError, ValidationError
from apps.shared.infra.db.models import AclGrant
from apps.tenant_app_service.agents.tools import report
from apps.tenant_app_service.agents.tools.tool_result import ToolResult, ToolResultStatus
from tests.integration.tool_integration_helpers import (
    build_runnable_config_for_actor,
    patch_agent_tool_db_session,
    seed_actor_records,
    seed_base_records,
)


@pytest.mark.asyncio
async def test_report_tools_flow(async_db_session, runtime_context, runnable_config, monkeypatch):
    patch_agent_tool_db_session(monkeypatch, report, async_db_session)
    await seed_base_records(async_db_session, runtime_context)

    created = await report.create_report.ainvoke(
        {"title": "Integration Report", "content": "hello report"},
        config=runnable_config,
    )
    created_payload = json.loads(created.content)
    report_id = created_payload["id"]
    assert created_payload["artifact"] is not None
    assert created_payload["report_url"] == f"/reports/{report_id}"

    loaded = await report.get_report.ainvoke({"report_id": report_id}, config=runnable_config)
    loaded_payload = json.loads(loaded.content)
    assert loaded_payload["id"] == report_id
    assert loaded_payload["metadata"].get("length") == len("hello report")
    assert loaded_payload["content"] == "hello report"

    await report.update_report.ainvoke(
        {"report_id": report_id, "content": "updated report content"},
        config=runnable_config,
    )
    reloaded = await report.get_report.ainvoke({"report_id": report_id}, config=runnable_config)
    reloaded_payload = json.loads(reloaded.content)
    assert reloaded_payload["content"] == "updated report content"
    assert reloaded_payload["title"] == "Integration Report"


@pytest.mark.asyncio
async def test_list_reports_returns_metadata_with_empty_content(
    async_db_session, runtime_context, runnable_config, monkeypatch
):
    patch_agent_tool_db_session(monkeypatch, report, async_db_session)
    await seed_base_records(async_db_session, runtime_context)

    created = await report.create_report.ainvoke(
        {"title": "Listed Report", "content": "list me"},
        config=runnable_config,
    )
    report_id = json.loads(created.content)["id"]

    listed = await report.list_reports.ainvoke({"limit": 50, "offset": 0}, config=runnable_config)
    listed_payload = json.loads(listed.content)
    row = next(r for r in listed_payload["reports"] if r["id"] == report_id)

    assert row["content"] == ""
    assert row["metadata"].get("length") == len("list me")
    assert row["storage"] == "inline"
    assert row["report_url"] == f"/reports/{report_id}"


@pytest.mark.asyncio
async def test_list_reports_hides_inaccessible_reports(
    async_db_session, runtime_context, runnable_config, monkeypatch
):
    patch_agent_tool_db_session(monkeypatch, report, async_db_session)
    await seed_base_records(async_db_session, runtime_context)

    other_user_id = 457
    other_thread_id = "thread_test_457_other"
    await seed_actor_records(
        async_db_session,
        runtime_context,
        user_id=other_user_id,
        username="listother",
        role="analyst",
        thread_id=other_thread_id,
    )
    other_config = build_runnable_config_for_actor(
        runtime_context,
        user_id=other_user_id,
        username="listother",
        role="analyst",
        thread_id=other_thread_id,
    )

    created = await report.create_report.ainvoke(
        {"title": "Owner-only list", "content": "secret"},
        config=runnable_config,
    )
    owner_report_id = json.loads(created.content)["id"]

    listed = await report.list_reports.ainvoke({"limit": 50, "offset": 0}, config=other_config)
    listed_payload = json.loads(listed.content)
    assert owner_report_id not in {row["id"] for row in listed_payload["reports"]}


@pytest.mark.asyncio
async def test_get_report_permission_denied_without_share(
    async_db_session, runtime_context, runnable_config, monkeypatch
):
    patch_agent_tool_db_session(monkeypatch, report, async_db_session)
    await seed_base_records(async_db_session, runtime_context)

    other_user_id = 458
    other_thread_id = "thread_test_458_other"
    await seed_actor_records(
        async_db_session,
        runtime_context,
        user_id=other_user_id,
        username="getdenied",
        role="analyst",
        thread_id=other_thread_id,
    )
    other_config = build_runnable_config_for_actor(
        runtime_context,
        user_id=other_user_id,
        username="getdenied",
        role="analyst",
        thread_id=other_thread_id,
    )

    created = await report.create_report.ainvoke(
        {"title": "Private", "content": "nope"},
        config=runnable_config,
    )
    report_id = json.loads(created.content)["id"]

    with pytest.raises(AuthorizationError):
        await report.get_report.ainvoke({"report_id": report_id}, config=other_config)


@pytest.mark.asyncio
async def test_workspace_report_tools_flow(
    async_db_session, runtime_context, runnable_config, monkeypatch, tmp_path: Path
):
    patch_agent_tool_db_session(monkeypatch, report, async_db_session)
    await seed_base_records(async_db_session, runtime_context)
    data_root = str(tmp_path / "data_ws_tool_flow")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant_id = runtime_context.user.tenant_id
    user_id = runtime_context.user.user_id
    workspace = Path(data_root) / "tenants" / f"tenant_{tenant_id}" / "workspace" / f"user_{user_id}"
    deck = workspace / "threads" / "deck-int"
    deck.mkdir(parents=True, exist_ok=True)
    (deck / "index.html").write_text(
        "<html><head><title>Integration Deck</title></head><body></body></html>",
        encoding="utf-8",
    )

    published = await report.publish_workspace_report.ainvoke(
        {
            "title": "index",
            "entry_path": "threads/deck-int/index.html",
            "summary": "Deck summary blurb",
        },
        config=runnable_config,
    )
    published_payload = json.loads(published.content)
    report_id = published_payload["id"]
    assert published_payload["storage"] == "workspace"
    assert published_payload["metadata"]["entry_path"] == "threads/deck-int/index.html"

    loaded = await report.get_report.ainvoke({"report_id": report_id}, config=runnable_config)
    loaded_payload = json.loads(loaded.content)
    assert loaded_payload["storage"] == "workspace"
    assert loaded_payload["metadata"]["entry_path"] == "threads/deck-int/index.html"
    assert loaded_payload["content"] == "Deck summary blurb"
    assert loaded_payload["title"] == "Integration Deck"

    await report.update_report.ainvoke(
        {"report_id": report_id, "title": "Renamed deck"},
        config=runnable_config,
    )
    reloaded = await report.get_report.ainvoke({"report_id": report_id}, config=runnable_config)
    assert json.loads(reloaded.content)["title"] == "Renamed deck"

    with pytest.raises(ValidationError) as exc:
        await report.update_report.ainvoke(
            {"report_id": report_id, "content": "cannot patch html body here"},
            config=runnable_config,
        )
    assert exc.value.details.get("code") == "REPORT_WORKSPACE_CONTENT_IMMUTABLE"


@pytest.mark.asyncio
async def test_create_report_permission_denied(async_db_session, runtime_context, runnable_config, monkeypatch):
    patch_agent_tool_db_session(monkeypatch, report, async_db_session)
    await seed_base_records(async_db_session, runtime_context)

    async def _deny(*args, **kwargs):
        return ToolResult.error_result("You do not have permission to create reports", code="PERMISSION_DENIED")

    monkeypatch.setattr(report, "tool_rbac_denied", _deny)

    denied = await report.create_report.ainvoke(
        {"title": "Denied Report", "content": "blocked"},
        config=runnable_config,
    )
    assert denied.status == ToolResultStatus.ERROR
    assert denied.error is not None
    assert denied.error.code == "PERMISSION_DENIED"


@pytest.mark.asyncio
async def test_report_tool_access_respects_share_permission(
    async_db_session,
    runtime_context,
    runnable_config,
    monkeypatch,
):
    patch_agent_tool_db_session(monkeypatch, report, async_db_session)
    await seed_base_records(async_db_session, runtime_context)

    other_user_id = 456
    other_thread_id = "thread_test_456_other"
    await seed_actor_records(
        async_db_session,
        runtime_context,
        user_id=other_user_id,
        username="otheruser",
        role="analyst",
        thread_id=other_thread_id,
    )
    other_user_config = build_runnable_config_for_actor(
        runtime_context,
        user_id=other_user_id,
        username="otheruser",
        role="analyst",
        thread_id=other_thread_id,
    )

    created = await report.create_report.ainvoke(
        {"title": "Shared Report", "content": "owner content"},
        config=runnable_config,
    )
    created_payload = json.loads(created.content)
    report_id = created_payload["id"]

    with pytest.raises(AuthorizationError):
        await report.get_report.ainvoke({"report_id": report_id}, config=other_user_config)

    async_db_session.add(
        AclGrant(
            tenant_id=runtime_context.user.tenant_id,
            resource_type="report",
            resource_id=report_id,
            principal_type="user",
            principal_id=str(other_user_id),
            permission="read",
            effect="allow",
            created_by=runtime_context.user.user_id,
        )
    )
    await async_db_session.commit()

    shared_read = await report.get_report.ainvoke({"report_id": report_id}, config=other_user_config)
    shared_read_payload = json.loads(shared_read.content)
    assert shared_read_payload["id"] == report_id

    with pytest.raises(AuthorizationError):
        await report.update_report.ainvoke(
            {"report_id": report_id, "content": "should fail for read share"},
            config=other_user_config,
        )

    share = (
        await async_db_session.execute(
            select(AclGrant).where(
                AclGrant.tenant_id == runtime_context.user.tenant_id,
                AclGrant.resource_type == "report",
                AclGrant.resource_id == report_id,
                AclGrant.principal_type == "user",
                AclGrant.principal_id == str(other_user_id),
                AclGrant.effect == "allow",
            )
        )
    ).scalar_one()
    share.permission = "write"
    await async_db_session.commit()

    with pytest.raises(AuthorizationError):
        await report.update_report.ainvoke(
            {"report_id": report_id, "content": "still denied for non-owner"},
            config=other_user_config,
        )
