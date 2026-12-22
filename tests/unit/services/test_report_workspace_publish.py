"""Publish workspace HTML as a durable report."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.config import EnvConfig
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.db.models import Tenant, User
from apps.shared.report.domain import REPORT_METADATA_STORAGE, REPORT_STORAGE_WORKSPACE
from apps.shared.report.service import ReportService


@pytest.mark.asyncio
async def test_publish_workspace_report_creates_pointer(async_db_session, tmp_path: Path, monkeypatch):
    data_root = str(tmp_path / "data")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_report", slug="tenant_ws_report", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_report_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    workspace = (
        Path(data_root) / "tenants" / f"tenant_{tenant.id}" / "workspace" / f"user_{owner.id}"
    )
    workspace.mkdir(parents=True, exist_ok=True)
    entry = workspace / "presentations" / "deck"
    entry.mkdir(parents=True, exist_ok=True)
    (entry / "index.html").write_text("<html><body>Deck</body></html>", encoding="utf-8")

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    result = await service.publish_workspace_for_actor(
        actor=actor,
        title="Q4 Deck",
        entry_path="presentations/deck/index.html",
    )

    assert result.report.title == "Q4 Deck"
    assert result.report.report_metadata[REPORT_METADATA_STORAGE] == REPORT_STORAGE_WORKSPACE
    assert result.artifact is not None

    payload, _path = await service.read_workspace_asset_for_actor(
        report_id=result.report.id,
        asset_path="index.html",
        actor=actor,
    )
    assert b"Deck" in payload
    assert result.report.report_metadata.get("entry_asset_path") == "index.html"
    published = result.report.report_metadata.get("published_assets")
    assert isinstance(published, list)
    assert "presentations/deck/index.html" in published


@pytest.mark.asyncio
async def test_publish_workspace_report_uses_html_title_when_generic(async_db_session, tmp_path: Path, monkeypatch):
    data_root = str(tmp_path / "data_html_title")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_html_title", slug="tenant_ws_html_title", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_html_title_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    workspace = (
        Path(data_root) / "tenants" / f"tenant_{tenant.id}" / "workspace" / f"user_{owner.id}"
    )
    deck_dir = workspace / "threads" / "nextgen"
    deck_dir.mkdir(parents=True, exist_ok=True)
    (deck_dir / "index.html").write_text(
        "<html><head><title>Next-Gen E-Commerce · HLSD</title></head><body></body></html>",
        encoding="utf-8",
    )

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    result = await service.publish_workspace_for_actor(
        actor=actor,
        title="index",
        entry_path="threads/nextgen/index.html",
    )

    assert result.report.title == "Next-Gen E-Commerce · HLSD"


@pytest.mark.asyncio
async def test_update_workspace_report_title_only(async_db_session, tmp_path: Path, monkeypatch):
    data_root = str(tmp_path / "data_ws_update")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_update", slug="tenant_ws_update", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_update_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    workspace = (
        Path(data_root) / "tenants" / f"tenant_{tenant.id}" / "workspace" / f"user_{owner.id}"
    )
    entry = workspace / "decks" / "x"
    entry.mkdir(parents=True, exist_ok=True)
    (entry / "index.html").write_text("<html><body>Deck</body></html>", encoding="utf-8")

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    published = await service.publish_workspace_for_actor(
        actor=actor,
        title="index",
        entry_path="decks/x/index.html",
    )

    updated = await service.update_report_for_actor(
        report_id=published.report.id,
        actor=actor,
        title="Renamed deck",
    )

    assert updated.title == "Renamed deck"


@pytest.mark.asyncio
async def test_update_workspace_report_rejects_content_and_format(async_db_session, tmp_path: Path, monkeypatch):
    data_root = str(tmp_path / "data_ws_reject")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_reject", slug="tenant_ws_reject", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_reject_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    workspace = (
        Path(data_root) / "tenants" / f"tenant_{tenant.id}" / "workspace" / f"user_{owner.id}"
    )
    entry = workspace / "decks" / "y"
    entry.mkdir(parents=True, exist_ok=True)
    (entry / "index.html").write_text("<html><body>Deck</body></html>", encoding="utf-8")

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    published = await service.publish_workspace_for_actor(
        actor=actor,
        title="Deck",
        entry_path="decks/y/index.html",
    )

    with pytest.raises(ValidationError) as content_exc:
        await service.update_report_for_actor(
            report_id=published.report.id,
            actor=actor,
            content="not allowed",
        )
    assert content_exc.value.details.get("code") == "REPORT_WORKSPACE_CONTENT_IMMUTABLE"

    with pytest.raises(ValidationError) as format_exc:
        await service.update_report_for_actor(
            report_id=published.report.id,
            actor=actor,
            format="markdown",
        )
    assert format_exc.value.details.get("code") == "REPORT_WORKSPACE_FORMAT_IMMUTABLE"


@pytest.mark.asyncio
async def test_publish_workspace_report_serves_parent_static_assets(
    async_db_session, tmp_path: Path, monkeypatch
):
    data_root = str(tmp_path / "data_parent_assets")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_parent", slug="tenant_ws_parent", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_parent_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    workspace = (
        Path(data_root) / "tenants" / f"tenant_{tenant.id}" / "workspace" / f"user_{owner.id}"
    )
    (workspace / "assets").mkdir(parents=True)
    (workspace / "threads" / "deck").mkdir(parents=True)
    (workspace / "assets" / "runtime.js").write_text("window.__deck = true;", encoding="utf-8")
    (workspace / "threads" / "deck" / "index.html").write_text(
        '<html><body><script src="../../assets/runtime.js"></script></body></html>',
        encoding="utf-8",
    )

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    result = await service.publish_workspace_for_actor(
        actor=actor,
        title="Parent asset deck",
        entry_path="threads/deck/index.html",
    )
    published = result.report.report_metadata.get("published_assets")
    assert "assets/runtime.js" in published

    runtime_payload, _ = await service.read_workspace_asset_for_actor(
        report_id=result.report.id,
        asset_path="assets/runtime.js",
        actor=actor,
    )
    assert b"__deck" in runtime_payload

    entry_payload, _ = await service.read_workspace_asset_for_actor(
        report_id=result.report.id,
        asset_path="threads/deck/index.html",
        actor=actor,
    )
    assert b"runtime.js" in entry_payload


@pytest.mark.asyncio
async def test_refresh_workspace_report_recomputes_published_assets(
    async_db_session, tmp_path: Path, monkeypatch
):
    data_root = str(tmp_path / "data_refresh")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_refresh", slug="tenant_ws_refresh", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_refresh_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    thread_dir = (
        Path(data_root)
        / "tenants"
        / f"tenant_{tenant.id}"
        / "workspace"
        / f"user_{owner.id}"
        / "threads"
        / "deck"
    )
    thread_dir.mkdir(parents=True)
    (thread_dir / "index.html").write_text("<html><body>v1</body></html>", encoding="utf-8")

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    created = await service.publish_workspace_for_actor(
        actor=actor,
        title="Deck",
        entry_path="threads/deck/index.html",
    )
    published_before = created.report.report_metadata.get("published_assets")
    assert published_before == ["threads/deck/index.html"]

    (thread_dir / "vendor").mkdir()
    (thread_dir / "vendor" / "theme.css").write_text("body{color:red}", encoding="utf-8")
    (thread_dir / "index.html").write_text(
        '<html><link rel="stylesheet" href="vendor/theme.css"></html>',
        encoding="utf-8",
    )

    refreshed = await service.refresh_workspace_report_for_actor(
        actor=actor,
        entry_path="threads/deck/index.html",
    )
    published_after = refreshed.report_metadata.get("published_assets")
    assert "threads/deck/vendor/theme.css" in published_after

    theme_payload, _ = await service.read_workspace_asset_for_actor(
        report_id=created.report.id,
        asset_path="threads/deck/vendor/theme.css",
        actor=actor,
    )
    assert b"color:red" in theme_payload


@pytest.mark.asyncio
async def test_publish_workspace_rejects_duplicate_entry(async_db_session, tmp_path: Path, monkeypatch):
    data_root = str(tmp_path / "data_dup")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_dup", slug="tenant_ws_dup", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_dup_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    workspace = (
        Path(data_root) / "tenants" / f"tenant_{tenant.id}" / "workspace" / f"user_{owner.id}" / "deck"
    )
    workspace.mkdir(parents=True, exist_ok=True)
    (workspace / "index.html").write_text("<html></html>", encoding="utf-8")

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    await service.publish_workspace_for_actor(
        actor=actor,
        title="First",
        entry_path="deck/index.html",
    )

    with pytest.raises(ValidationError) as exc:
        await service.publish_workspace_for_actor(
            actor=actor,
            title="Second",
            entry_path="deck/index.html",
        )
    assert exc.value.details.get("code") == "REPORT_WORKSPACE_ALREADY_PUBLISHED"
    assert exc.value.details.get("report_id") is not None


@pytest.mark.asyncio
async def test_publish_workspace_rejects_non_html_entry(async_db_session, tmp_path: Path, monkeypatch):
    tenant = Tenant(name="tenant_ws_report_html", slug="tenant_ws_report_html", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_report_owner_html",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    with pytest.raises(ValidationError):
        await service.publish_workspace_for_actor(
            actor=actor,
            title="Not HTML",
            entry_path="notes/readme.md",
        )


@pytest.mark.asyncio
async def test_read_workspace_asset_rejects_inline_report(async_db_session):
    tenant = Tenant(name="tenant_inline_ws", slug="tenant_inline_ws", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="inline_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    created = await service.create_report(
        title="Inline",
        content="# Hello",
        owner_id=owner.id,
        format="markdown",
    )

    with pytest.raises(ValidationError, match="not workspace-backed"):
        await service.read_workspace_asset_for_actor(
            report_id=created.report.id,
            asset_path="index.html",
            actor=actor,
        )