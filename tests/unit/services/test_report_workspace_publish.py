"""Publish workspace HTML as a durable report."""

from __future__ import annotations

from pathlib import Path

import pytest

from apps.config import EnvConfig
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import ResourceNotFoundError, ValidationError
from apps.shared.infra.db.models import Tenant, User
from apps.shared.report.domain import (
    REPORT_METADATA_BASE_PATH,
    REPORT_METADATA_ENTRY_PATH,
    REPORT_METADATA_STORAGE,
    REPORT_STORAGE_WORKSPACE,
)
from apps.shared.report.workspace import REPORT_METADATA_ENTRY_ASSET_PATH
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

    payload, _path, _is_entry, _grants = await service.read_workspace_asset_for_actor(
        report_id=result.report.id,
        asset_path="index.html",
        actor=actor,
    )
    assert b"Deck" in payload
    assert result.report.report_metadata.get("entry_asset_path") == "index.html"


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
async def test_publish_workspace_rejects_entry_at_workspace_root(
    async_db_session, tmp_path: Path, monkeypatch
):
    data_root = str(tmp_path / "data_root_entry")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_root", slug="tenant_ws_root", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_root_owner",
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
    (workspace / "index.html").write_text("<html><body>root</body></html>", encoding="utf-8")
    (workspace / ".env").write_text("DB_PASSWORD=secret\n", encoding="utf-8")

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    with pytest.raises(ValidationError) as exc:
        await service.publish_workspace_for_actor(
            actor=actor,
            title="Root deck",
            entry_path="index.html",
        )
    assert exc.value.details.get("code") == "REPORT_WORKSPACE_ENTRY_AT_ROOT"


@pytest.mark.asyncio
async def test_read_workspace_asset_blocks_sensitive_and_hidden_files(
    async_db_session, tmp_path: Path, monkeypatch
):
    data_root = str(tmp_path / "data_sensitive")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_leak", slug="tenant_ws_leak", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_leak_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    deck = (
        Path(data_root)
        / "tenants"
        / f"tenant_{tenant.id}"
        / "workspace"
        / f"user_{owner.id}"
        / "presentations"
        / "deck"
    )
    deck.mkdir(parents=True, exist_ok=True)
    (deck / "index.html").write_text("<html><body>Deck</body></html>", encoding="utf-8")
    (deck / "app.css").write_text("body { margin: 0; }", encoding="utf-8")
    (deck / ".env").write_text("DB_PASSWORD=secret\n", encoding="utf-8")

    workspace_root = deck.parent.parent
    (workspace_root / "payroll_export.sql").write_text("select * from payroll;", encoding="utf-8")

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    result = await service.publish_workspace_for_actor(
        actor=actor,
        title="Leaks",
        entry_path="presentations/deck/index.html",
    )

    payload, _, _is_entry, _grants = await service.read_workspace_asset_for_actor(
        report_id=result.report.id,
        asset_path="app.css",
        actor=actor,
    )
    assert b"margin: 0" in payload

    for asset_path in (
        ".env",
        "../payroll_export.sql",
        "../../payroll_export.sql",
        "payroll_export.sql",
    ):
        with pytest.raises((ValidationError, ResourceNotFoundError)):
            await service.read_workspace_asset_for_actor(
                report_id=result.report.id,
                asset_path=asset_path,
                actor=actor,
            )


@pytest.mark.asyncio
async def test_read_workspace_asset_legacy_root_only_serves_entry_file(
    async_db_session, tmp_path: Path, monkeypatch
):
    data_root = str(tmp_path / "data_legacy_root")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_legacy", slug="tenant_ws_legacy", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_legacy_owner",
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
    deck = workspace / "presentations" / "deck"
    deck.mkdir(parents=True, exist_ok=True)
    (workspace / "index.html").write_text("<html><body>root</body></html>", encoding="utf-8")
    (workspace / "secrets.json").write_text('{"a": 1}', encoding="utf-8")
    (deck / "index.html").write_text("<html><body>nested</body></html>", encoding="utf-8")

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    created = await service.create_report(
        title="Legacy root",
        content="",
        owner_id=owner.id,
        format="html",
        report_metadata={
            REPORT_METADATA_STORAGE: REPORT_STORAGE_WORKSPACE,
            REPORT_METADATA_ENTRY_PATH: "index.html",
            REPORT_METADATA_BASE_PATH: "",
            REPORT_METADATA_ENTRY_ASSET_PATH: "index.html",
        },
    )

    payload, _, _is_entry, _grants = await service.read_workspace_asset_for_actor(
        report_id=created.report.id,
        asset_path="index.html",
        actor=actor,
    )
    assert b"root" in payload

    for asset_path in ("secrets.json", "presentations/deck/index.html"):
        with pytest.raises(ResourceNotFoundError):
            await service.read_workspace_asset_for_actor(
                report_id=created.report.id,
                asset_path=asset_path,
                actor=actor,
            )


@pytest.mark.asyncio
async def test_publish_workspace_rejects_hidden_directory_entry(
    async_db_session, tmp_path: Path, monkeypatch
):
    data_root = str(tmp_path / "data_hidden_dir")
    monkeypatch.setattr(EnvConfig, "DATA_ROOT_PATH", data_root)

    tenant = Tenant(name="tenant_ws_hidden", slug="tenant_ws_hidden", config=None)
    async_db_session.add(tenant)
    await async_db_session.flush()

    owner = User(
        username="ws_hidden_owner",
        email=None,
        hashed_password="hashed",
        role="member",
        tenant_id=tenant.id,
    )
    async_db_session.add(owner)
    await async_db_session.flush()

    site = (
        Path(data_root)
        / "tenants"
        / f"tenant_{tenant.id}"
        / "workspace"
        / f"user_{owner.id}"
        / ".site"
    )
    site.mkdir(parents=True, exist_ok=True)
    (site / "index.html").write_text("<html><body>hidden dir</body></html>", encoding="utf-8")

    service = ReportService.create(tenant_id=tenant.id, db_session=async_db_session)
    actor = ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role)

    with pytest.raises(ValidationError) as exc:
        await service.publish_workspace_for_actor(
            actor=actor,
            title="Hidden site",
            entry_path=".site/index.html",
        )
    assert exc.value.details.get("code") == "REPORT_WORKSPACE_HIDDEN_PATH"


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