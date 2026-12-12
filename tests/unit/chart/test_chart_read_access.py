"""Unit tests for chart read authorization (direct ACL, transitive report embed, embed allowlist).

PR #179 turns a report into an untrusted-HTML container and scopes the capability
cookie to the ``chart_ids`` allowlist, which is computed from
``validate_embedded_chart_ids``. These tests go *through* that check rather than
around it: deleting the membership loop or the transitive report-embed branch makes
them fail.
"""

from uuid import uuid4

import pytest

from apps.shared.chart.access import (
    _can_read_via_report_embed,
    require_chart_read_access,
    validate_embedded_chart_ids,
)
from apps.shared.chart.embed import EMBEDDED_CHART_IDS_METADATA_KEY
from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import AuthorizationError, ResourceNotFoundError
from apps.shared.infra.db.models import Artifact, Chart, Report, ResourceAcl
from apps.shared.report.repository import ReportRepository
from tests.helpers.artifact_access_fixtures import create_tenant_with_users, grant_artifact_acl


def _suffix() -> str:
    return uuid4().hex[:8]


async def _create_chart(db, *, tenant_id: int, owner_id: int, title: str = "Chart") -> Chart:
    chart = Chart(tenant_id=tenant_id, owner_id=owner_id, thread_id=f"thread_{_suffix()}", title=title)
    db.add(chart)
    await db.flush()
    db.add(
        Artifact(
            tenant_id=tenant_id,
            owner_id=owner_id,
            source_thread_id=None,
            artifact_type="chart",
            resource_id=chart.id,
            title=title,
            url=f"/charts/{chart.id}/image.svg",
            artifact_metadata={"chart_id": chart.id},
        )
    )
    await db.commit()
    await db.refresh(chart)
    return chart


async def _create_report(db, *, tenant_id: int, owner_id: int, embedded_chart_ids: list[int]) -> Report:
    report = Report(
        tenant_id=tenant_id,
        owner_id=owner_id,
        source_thread_id=None,
        title="Report",
        content="body",
        format="markdown",
        report_metadata={EMBEDDED_CHART_IDS_METADATA_KEY: embedded_chart_ids},
    )
    db.add(report)
    await db.flush()
    db.add(
        Artifact(
            tenant_id=tenant_id,
            owner_id=owner_id,
            source_thread_id=None,
            artifact_type="report",
            resource_id=report.id,
            title=report.title,
            url=f"/reports/{report.id}/embed",
            artifact_metadata={},
        )
    )
    await db.commit()
    await db.refresh(report)
    return report


@pytest.mark.asyncio
async def test_validate_embedded_chart_ids_rejects_chart_without_read_access(async_db_session):
    """The membership loop must actually deny: a peer with no grant cannot embed a foreign chart."""
    tenant, owner, peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )
    chart = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id)

    with pytest.raises(AuthorizationError, match="Access denied"):
        await validate_embedded_chart_ids(
            db=async_db_session,
            tenant_id=tenant.id,
            actor=ActorContext(tenant_id=tenant.id, user_id=peer.id, user_role=peer.role),
            chart_ids=[chart.id],
        )


@pytest.mark.asyncio
async def test_validate_embedded_chart_ids_allows_owner(async_db_session):
    tenant, owner, _peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )
    first = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id, title="A")
    second = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id, title="B")

    await validate_embedded_chart_ids(
        db=async_db_session,
        tenant_id=tenant.id,
        actor=ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role),
        chart_ids=[first.id, second.id],
    )


@pytest.mark.asyncio
async def test_validate_embedded_chart_ids_empty_list_is_noop(async_db_session):
    """Empty allowlist stays empty rather than accidentally widening to anything."""
    tenant, peer, _owner = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )

    await validate_embedded_chart_ids(
        db=async_db_session,
        tenant_id=tenant.id,
        actor=ActorContext(tenant_id=tenant.id, user_id=peer.id, user_role=peer.role),
        chart_ids=[],
    )


@pytest.mark.asyncio
async def test_validate_embedded_chart_ids_denies_on_first_unreadable_chart(async_db_session):
    """A readable chart earlier in the list must not short-circuit the unreadable one after it."""
    tenant, owner, peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )
    shared = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id, title="Shared")
    await grant_artifact_acl(
        async_db_session,
        tenant_id=tenant.id,
        artifact_type="chart",
        resource_id=shared.id,
        owner_id=owner.id,
        grantee_user_id=peer.id,
        permission="read",
    )
    private = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id, title="Private")

    with pytest.raises(AuthorizationError, match="Access denied"):
        await validate_embedded_chart_ids(
            db=async_db_session,
            tenant_id=tenant.id,
            actor=ActorContext(tenant_id=tenant.id, user_id=peer.id, user_role=peer.role),
            chart_ids=[shared.id, private.id],
        )


@pytest.mark.asyncio
async def test_can_read_via_report_embed_allows_reader_of_embedding_report(async_db_session):
    """Transitive path: the reader cannot read the chart, but reads a report that embeds it."""
    tenant, owner, peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )
    chart = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id)
    report = await _create_report(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        embedded_chart_ids=[chart.id],
    )
    await grant_artifact_acl(
        async_db_session,
        tenant_id=tenant.id,
        artifact_type="report",
        resource_id=report.id,
        owner_id=owner.id,
        grantee_user_id=peer.id,
        permission="read",
    )
    actor = ActorContext(tenant_id=tenant.id, user_id=peer.id, user_role=peer.role)

    assert await _can_read_via_report_embed(db=async_db_session, tenant_id=tenant.id, actor=actor, chart_id=chart.id)
    await require_chart_read_access(db=async_db_session, tenant_id=tenant.id, actor=actor, chart_id=chart.id)


@pytest.mark.asyncio
async def test_can_read_via_report_embed_ignores_unauthorized_report(async_db_session):
    """An ACL-locked report that embeds the chart must not grant transitive access."""
    tenant, owner, peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )
    chart = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id)
    await _create_report(async_db_session, tenant_id=tenant.id, owner_id=owner.id, embedded_chart_ids=[chart.id])
    actor = ActorContext(tenant_id=tenant.id, user_id=peer.id, user_role=peer.role)

    assert not await _can_read_via_report_embed(
        db=async_db_session, tenant_id=tenant.id, actor=actor, chart_id=chart.id
    )
    with pytest.raises(AuthorizationError, match="Access denied"):
        await require_chart_read_access(db=async_db_session, tenant_id=tenant.id, actor=actor, chart_id=chart.id)


@pytest.mark.asyncio
async def test_can_read_via_report_embed_rechecks_guard_on_listed_report(async_db_session):
    """A report the listing SQL surfaces must still pass the ACL guard before it grants chart access.

    ``list_for_user_access`` filters on ``reports.owner_id`` / ``artifacts.owner_id``, while the
    guard resolves the effective owner from the ``resource_acls`` row. When those disagree the
    listing is optimistic, so the transitive path cannot trust it — it has to re-check.
    """
    tenant, owner, peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )
    chart = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id)
    report = await _create_report(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=peer.id,
        embedded_chart_ids=[chart.id],
    )
    async_db_session.add(
        ResourceAcl(
            tenant_id=tenant.id,
            resource_type="report",
            resource_id=report.id,
            owner_id=owner.id,
            status="active",
        )
    )
    await async_db_session.commit()

    listed = await ReportRepository(async_db_session).list_for_user_access(
        tenant_id=tenant.id,
        user_id=peer.id,
    )
    assert {row.id for row in listed} == {report.id}, "fixture must surface the report to the listing query"

    assert not await _can_read_via_report_embed(
        db=async_db_session,
        tenant_id=tenant.id,
        actor=ActorContext(tenant_id=tenant.id, user_id=peer.id, user_role=peer.role),
        chart_id=chart.id,
    )


@pytest.mark.asyncio
async def test_can_read_via_report_embed_false_when_report_embeds_other_chart(async_db_session):
    """Embedding chart A must not unlock chart B."""
    tenant, owner, peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )
    embedded = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id, title="Embedded")
    other = await _create_chart(async_db_session, tenant_id=tenant.id, owner_id=owner.id, title="Other")
    report = await _create_report(
        async_db_session,
        tenant_id=tenant.id,
        owner_id=owner.id,
        embedded_chart_ids=[embedded.id],
    )
    await grant_artifact_acl(
        async_db_session,
        tenant_id=tenant.id,
        artifact_type="report",
        resource_id=report.id,
        owner_id=owner.id,
        grantee_user_id=peer.id,
        permission="read",
    )
    actor = ActorContext(tenant_id=tenant.id, user_id=peer.id, user_role=peer.role)

    assert not await _can_read_via_report_embed(
        db=async_db_session, tenant_id=tenant.id, actor=actor, chart_id=other.id
    )


@pytest.mark.asyncio
async def test_require_chart_read_access_missing_chart_raises_not_found(async_db_session):
    tenant, owner, _peer = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_{_suffix()}",
        peer_username=f"peer_{_suffix()}",
    )

    with pytest.raises(ResourceNotFoundError, match="Chart not found"):
        await require_chart_read_access(
            db=async_db_session,
            tenant_id=tenant.id,
            actor=ActorContext(tenant_id=tenant.id, user_id=owner.id, user_role=owner.role),
            chart_id=999_999,
        )


@pytest.mark.asyncio
async def test_require_chart_read_access_rejects_cross_tenant_chart(async_db_session):
    """A chart id from another tenant resolves as not found, never as an authorization bypass."""
    tenant_a, owner_a, _peer_a = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_a_{_suffix()}",
        peer_username=f"peer_a_{_suffix()}",
    )
    tenant_b, owner_b, _peer_b = await create_tenant_with_users(
        async_db_session,
        owner_username=f"owner_b_{_suffix()}",
        peer_username=f"peer_b_{_suffix()}",
    )
    foreign = await _create_chart(async_db_session, tenant_id=tenant_b.id, owner_id=owner_b.id)

    with pytest.raises(ResourceNotFoundError, match="Chart not found"):
        await require_chart_read_access(
            db=async_db_session,
            tenant_id=tenant_a.id,
            actor=ActorContext(tenant_id=tenant_a.id, user_id=owner_a.id, user_role=owner_a.role),
            chart_id=foreign.id,
        )
