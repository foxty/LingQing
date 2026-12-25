"""Normalize agent-supplied file references before authorization (no I/O)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

from apps.shared.common.object_key_layout import (
    SCOPE_WORKSPACE,
    TENANTS_SEGMENT,
    parse_tenant_id_from_token,
    parse_user_id_from_token,
)
from apps.shared.media.chat_paths import parse_chat_media_object_key
from apps.shared.user_workspace.domain import is_reserved_workspace_path, normalize_workspace_relative_path

_FILE_REF_UNAVAILABLE = "File is not available."

_UUID_ONLY = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_WORKSPACE_ALIAS = re.compile(r"^/?workspace/(?P<rel>.+)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class ParsedAgentFileRef:
    source: Literal["media", "workspace"]
    canonical_ref: str
    tenant_id: int
    user_id: int | None
    thread_id: str | None
    media_id: str | None
    workspace_relative: str | None
    display_name: str


class AgentFileRefError(ValueError):
    """Unusable or disallowed ``file_ref`` input."""


def reject_bare_uuid(file_ref: str) -> None:
    if _UUID_ONLY.fullmatch((file_ref or "").strip()):
        raise AgentFileRefError("Use file_ref from the attachment manifest or workspace paths, not a bare UUID.")


def parse_agent_file_ref(*, file_ref: str, tenant_id: int, user_id: int) -> ParsedAgentFileRef:
    """Classify and canonicalize a tool ``file_ref`` for the current actor (no I/O)."""
    if tenant_id < 1 or user_id < 1:
        raise AgentFileRefError(_FILE_REF_UNAVAILABLE)
    raw = (file_ref or "").strip()
    if not raw:
        raise AgentFileRefError(_FILE_REF_UNAVAILABLE)
    reject_bare_uuid(raw)

    workspace_alias = _WORKSPACE_ALIAS.match(raw.replace("\\", "/"))
    if workspace_alias is not None:
        raw = workspace_alias.group("rel")

    normalized = raw.replace("\\", "/").strip()
    if normalized.startswith("/"):
        normalized = normalized.lstrip("/")

    chat_parsed = parse_chat_media_object_key(normalized)
    if chat_parsed is not None:
        key_tenant, thread_id, media_id = chat_parsed
        if key_tenant != tenant_id:
            raise AgentFileRefError(_FILE_REF_UNAVAILABLE)
        name = PurePosixPath(normalized).name or "attachment"
        return ParsedAgentFileRef(
            source="media",
            canonical_ref=normalized,
            tenant_id=tenant_id,
            user_id=None,
            thread_id=thread_id,
            media_id=media_id,
            workspace_relative=None,
            display_name=name,
        )

    parts = [part for part in normalized.split("/") if part]
    if len(parts) >= 4 and parts[0] == TENANTS_SEGMENT:
        key_tenant = parse_tenant_id_from_token(parts[1])
        if key_tenant is None or key_tenant != tenant_id:
            raise AgentFileRefError(_FILE_REF_UNAVAILABLE)
        if len(parts) >= 5 and parts[2] == SCOPE_WORKSPACE:
            key_user = parse_user_id_from_token(parts[3])
            if key_user is None or key_user != user_id:
                raise AgentFileRefError(_FILE_REF_UNAVAILABLE)
            relative = "/".join(parts[4:])
            if not relative:
                raise AgentFileRefError(_FILE_REF_UNAVAILABLE)
            return _workspace_parsed(tenant_id, user_id, relative, canonical=normalized)

    try:
        relative = normalize_workspace_relative_path(normalized)
    except ValueError as exc:
        raise AgentFileRefError(_FILE_REF_UNAVAILABLE) from exc
    return _workspace_parsed(tenant_id, user_id, relative, canonical=relative)


def _workspace_parsed(tenant_id: int, user_id: int, relative: str, *, canonical: str) -> ParsedAgentFileRef:
    if is_reserved_workspace_path(relative):
        raise AgentFileRefError(_FILE_REF_UNAVAILABLE)
    name = PurePosixPath(relative).name or "file"
    return ParsedAgentFileRef(
        source="workspace",
        canonical_ref=canonical,
        tenant_id=tenant_id,
        user_id=user_id,
        thread_id=None,
        media_id=None,
        workspace_relative=relative,
        display_name=name,
    )
