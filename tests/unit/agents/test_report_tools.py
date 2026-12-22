"""Unit tests for report tools."""

import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pydantic
import pytest
from langchain_core.runnables import RunnableConfig

from apps.shared.common.exceptions import ValidationError
from apps.shared.report.schemas import ReportDTO
from apps.tenant_app_service.agents.tools import report as report_tool
from apps.tenant_app_service.agents.tools.tool_result import ToolResultStatus


def _report_dto(**overrides) -> ReportDTO:
    base = {
        "id": 1,
        "tenant_id": 1,
        "owner_id": 123,
        "source_thread_id": None,
        "title": "Title",
        "content": "body",
        "format": "markdown",
        "status": "active",
        "report_metadata": {},
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "updated_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "owner_username": None,
    }
    base.update(overrides)
    return ReportDTO(**base)


class _FakeSessionContext:
    class _Session:
        async def commit(self):
            return None

    async def __aenter__(self):
        return self._Session()

    async def __aexit__(self, exc_type, exc, tb):
        return False


def _fake_agent_tool_db_session(_config):
    return _FakeSessionContext()


class _FakeArtifact:
    def model_dump(self):
        return {"id": 1}


@pytest.mark.asyncio
async def test_create_report_tool_validates_format(monkeypatch, runnable_config):
    captured: dict = {}

    async def _fake_create_report(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            report=_report_dto(
                id=17,
                title=kwargs["title"],
                content=kwargs["content"],
                format=kwargs.get("format") or "markdown",
                report_metadata=kwargs.get("report_metadata") or {},
            ),
            artifact=_FakeArtifact(),
        )

    async def _allow(*args, **kwargs):
        return None

    fake_service = SimpleNamespace(create_report=_fake_create_report)

    monkeypatch.setattr(report_tool, "agent_tool_db_session", _fake_agent_tool_db_session)
    monkeypatch.setattr(report_tool, "tool_rbac_denied", _allow)
    monkeypatch.setattr(report_tool.ReportService, "create", lambda tenant_id, db_session: fake_service)

    content = "A" * 350
    result = await report_tool.create_report.ainvoke(
        {
            "title": "HTML Report",
            "content": content,
            "format": "html",
        },
        config=runnable_config,
    )
    payload = json.loads(result.content)

    assert result.status == ToolResultStatus.SUCCESS
    assert captured["title"] == "HTML Report"
    assert captured["format"] == "html"
    assert captured["report_metadata"]["length"] == 350
    assert payload["id"] == 17
    assert payload["report_url"] == "/reports/17"
    assert payload["metadata"]["length"] == 350


@pytest.mark.asyncio
async def test_create_report_tool_uses_runtime_db_session(monkeypatch, runnable_config):
    runtime_session = object()
    captured_session: dict = {}

    class _PassthroughSessionContext:
        def __init__(self, session):
            self._session = session

        async def __aenter__(self):
            return self._session

        async def __aexit__(self, exc_type, exc, tb):
            return False

    def _runtime_agent_tool_db_session(config):
        session = config.get("configurable", {}).get("db_session")
        assert session is runtime_session
        return _PassthroughSessionContext(session)

    async def _fake_create_report(**kwargs):
        return SimpleNamespace(
            report=_report_dto(id=21, title=kwargs["title"], content=kwargs["content"]),
            artifact=_FakeArtifact(),
        )

    async def _allow(*args, **kwargs):
        return None

    fake_service = SimpleNamespace(create_report=_fake_create_report)

    def _capture_service_create(tenant_id, db_session):
        captured_session["session"] = db_session
        return fake_service

    monkeypatch.setattr(report_tool, "agent_tool_db_session", _runtime_agent_tool_db_session)
    monkeypatch.setattr(report_tool, "tool_rbac_denied", _allow)
    monkeypatch.setattr(report_tool.ReportService, "create", _capture_service_create)

    config = RunnableConfig(
        configurable={
            **runnable_config["configurable"],
            "db_session": runtime_session,
        }
    )

    result = await report_tool.create_report.ainvoke(
        {
            "title": "Scheduled Report",
            "content": "body",
        },
        config=config,
    )

    assert result.status == ToolResultStatus.SUCCESS
    assert captured_session["session"] is runtime_session


@pytest.mark.asyncio
async def test_create_report_tool_rejects_invalid_format(monkeypatch, runnable_config):
    async def _allow(*args, **kwargs):
        return None

    fake_service = SimpleNamespace()

    monkeypatch.setattr(report_tool, "agent_tool_db_session", _fake_agent_tool_db_session)
    monkeypatch.setattr(report_tool, "tool_rbac_denied", _allow)
    monkeypatch.setattr(report_tool.ReportService, "create", lambda tenant_id, db_session: fake_service)

    with pytest.raises(pydantic.ValidationError):
        await report_tool.create_report.ainvoke(
            {
                "title": "Invalid Format Report",
                "content": "content",
                "format": "xml",
            },
            config=runnable_config,
        )


@pytest.mark.asyncio
async def test_get_report_tool_returns_report_payload(monkeypatch, runnable_config):
    captured: dict = {}

    async def _fake_get_report_for_actor(report_id: int, *, actor):
        captured["report_id"] = report_id
        captured["actor"] = actor
        return _report_dto(
            id=report_id,
            title="Q1 Report",
            content="report body",
            source_thread_id="thread_1",
        )

    fake_service = SimpleNamespace(get_report_for_actor=_fake_get_report_for_actor)

    monkeypatch.setattr(report_tool, "agent_tool_db_session", _fake_agent_tool_db_session)
    monkeypatch.setattr(report_tool.ReportService, "create", lambda tenant_id, db_session: fake_service)

    result = await report_tool.get_report.ainvoke({"report_id": 9}, config=runnable_config)
    payload = json.loads(result.content)

    assert result.status == ToolResultStatus.SUCCESS
    assert captured["report_id"] == 9
    assert captured["actor"].user_id == 123
    assert payload["id"] == 9
    assert payload["title"] == "Q1 Report"
    assert payload["content"] == "report body"
    assert payload["report_url"] == "/reports/9"
    assert payload["storage"] == "inline"
    assert payload["metadata"] == {}


@pytest.mark.asyncio
async def test_update_report_tool_calls_service_with_owner(monkeypatch, runnable_config):
    captured: dict = {}

    async def _fake_update_report_for_actor(**kwargs):
        captured.update(kwargs)
        return _report_dto(
            id=kwargs["report_id"],
            title=kwargs.get("title") or "Updated title",
            content=kwargs.get("content") or "",
            format=kwargs.get("format") or "markdown",
            updated_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
        )

    fake_service = SimpleNamespace(update_report_for_actor=_fake_update_report_for_actor)

    monkeypatch.setattr(report_tool, "agent_tool_db_session", _fake_agent_tool_db_session)
    monkeypatch.setattr(report_tool.ReportService, "create", lambda tenant_id, db_session: fake_service)

    result = await report_tool.update_report.ainvoke(
        {
            "report_id": 11,
            "content": "new report content",
            "title": "New report title",
            "format": "html",
        },
        config=runnable_config,
    )
    payload = json.loads(result.content)

    assert result.status == ToolResultStatus.SUCCESS
    assert captured["report_id"] == 11
    assert captured["actor"].user_id == 123
    assert captured["content"] == "new report content"
    assert captured["report_metadata"]["length"] == len("new report content")
    assert payload["id"] == 11
    assert payload["report_url"] == "/reports/11"


@pytest.mark.asyncio
async def test_list_reports_tool_returns_summaries(monkeypatch, runnable_config):
    report_row = _report_dto(
        id=3,
        title="Board deck",
        content="",
        format="html",
        report_metadata={"storage": "workspace", "entry_path": "decks/board/index.html"},
        updated_at=datetime(2026, 2, 1, tzinfo=timezone.utc),
    )

    async def _fake_list_reports_for_actor(**kwargs):
        assert kwargs["limit"] == 25
        assert kwargs["offset"] == 5
        return [report_row]

    fake_service = SimpleNamespace(list_reports_for_actor=_fake_list_reports_for_actor)

    monkeypatch.setattr(report_tool, "agent_tool_db_session", _fake_agent_tool_db_session)
    monkeypatch.setattr(report_tool.ReportService, "create", lambda tenant_id, db_session: fake_service)

    result = await report_tool.list_reports.ainvoke({"limit": 25, "offset": 5}, config=runnable_config)
    payload = json.loads(result.content)

    assert result.status == ToolResultStatus.SUCCESS
    assert payload["count"] == 1
    assert payload["reports"][0]["id"] == 3
    assert payload["reports"][0]["storage"] == "workspace"
    assert payload["reports"][0]["metadata"]["entry_path"] == "decks/board/index.html"
    assert payload["reports"][0]["content"] == ""
    assert payload["reports"][0]["report_url"] == "/reports/3"


@pytest.mark.asyncio
async def test_update_report_tool_propagates_workspace_content_validation(monkeypatch, runnable_config):
    async def _fake_update_report_for_actor(**kwargs):
        raise ValidationError(
            "Workspace-backed reports store HTML in the workspace, not report content.",
            details={"code": "REPORT_WORKSPACE_CONTENT_IMMUTABLE"},
        )

    fake_service = SimpleNamespace(update_report_for_actor=_fake_update_report_for_actor)

    monkeypatch.setattr(report_tool, "agent_tool_db_session", _fake_agent_tool_db_session)
    monkeypatch.setattr(report_tool.ReportService, "create", lambda tenant_id, db_session: fake_service)

    with pytest.raises(ValidationError) as exc:
        await report_tool.update_report.ainvoke(
            {"report_id": 5, "content": "illegal body"},
            config=runnable_config,
        )
    assert exc.value.details.get("code") == "REPORT_WORKSPACE_CONTENT_IMMUTABLE"


@pytest.mark.asyncio
async def test_publish_workspace_report_tool(monkeypatch, runnable_config):
    async def _allow(*args, **kwargs):
        return None

    async def _fake_publish(**kwargs):
        return SimpleNamespace(
            report=_report_dto(
                id=88,
                title=kwargs["title"],
                content=kwargs.get("summary") or "",
                format="html",
                report_metadata={
                    "storage": "workspace",
                    "entry_path": kwargs["entry_path"],
                },
            ),
            artifact=_FakeArtifact(),
        )

    fake_service = SimpleNamespace(publish_workspace_for_actor=_fake_publish)

    monkeypatch.setattr(report_tool, "agent_tool_db_session", _fake_agent_tool_db_session)
    monkeypatch.setattr(report_tool, "tool_rbac_denied", _allow)
    monkeypatch.setattr(report_tool.ReportService, "create", lambda tenant_id, db_session: fake_service)

    result = await report_tool.publish_workspace_report.ainvoke(
        {"title": "Q4", "entry_path": "decks/q4/index.html", "summary": "Deck"},
        config=runnable_config,
    )
    payload = json.loads(result.content)

    assert result.status == ToolResultStatus.SUCCESS
    assert payload["id"] == 88
    assert payload["storage"] == "workspace"
    assert payload["metadata"]["entry_path"] == "decks/q4/index.html"
    assert payload["report_url"] == "/reports/88"
