"""Normalize channel inputs and assemble the shared human-message admission payload."""

from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from apps.shared.common.exceptions import AuthorizationError, ResourceNotFoundError, ValidationError
from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.chat.dtos.content_parts import (
    MAX_CONTENT_PARTS,
    ArtifactPart,
    ArtifactPartInput,
    ContentPart,
    IngressPart,
    MediaPartInput,
    TextPart,
)
from apps.tenant_app_service.chat.schemas import ChatRequest


@dataclass(frozen=True)
class HumanAdmitPayload:
    content: str
    metadata: dict | None
    media_ids: tuple[str, ...] = ()
    artifacts: dict[int, tuple[ArtifactPart, str | None]] = field(default_factory=dict)


class IngressMapper:
    """Map Workbench, queued/headless and Slack sends to the same part contract."""

    @staticmethod
    def normalize(request: ChatRequest) -> list[IngressPart]:
        msg = request.message
        parts: list[IngressPart] = [*(msg.content_parts or []), *msg.channel_media]
        seen = {part.artifact_id for part in parts if isinstance(part, ArtifactPartInput)}
        artifact_ids = request.selected_artifact_ids or (
            [request.selected_artifact_id] if request.selected_artifact_id is not None else []
        )
        if (parts or artifact_ids) and msg.content.strip():
            if not any(isinstance(part, TextPart) for part in parts):
                parts.insert(0, TextPart(type="text", text=msg.content))
        for artifact_id in artifact_ids:
            if artifact_id > 0 and artifact_id not in seen:
                parts.append(ArtifactPartInput(type="artifact", artifact_id=artifact_id))
                seen.add(artifact_id)
        if len(parts) > MAX_CONTENT_PARTS:
            raise ValidationError("Too many message content parts")
        return parts


async def resolve_artifacts(
    db: AsyncSession, user: UserDTO, ids: list[int]
) -> dict[int, tuple[ArtifactPart, str | None]]:
    from apps.shared.artifact.access import require_artifact_record_read

    resolved = {}
    for artifact_id in dict.fromkeys(ids):
        try:
            record = await require_artifact_record_read(
                db=db, tenant_id=user.tenant_id, user_id=user.id, user_role=user.role, artifact_id=artifact_id
            )
        except (AuthorizationError, ResourceNotFoundError):
            part = ArtifactPart(
                artifact_id=artifact_id, artifact_type="unknown", title=f"Artifact #{artifact_id}", inaccessible=True
            )
            resolved[artifact_id] = (part, None)
            continue
        resolved[artifact_id] = (
            ArtifactPart(
                artifact_id=record.id,
                artifact_type=record.artifact_type,
                title=record.title or "Untitled",
                resource_id=record.resource_id,
            ),
            record.url,
        )
    return resolved


def artifact_chips(parts: list[ContentPart]) -> list[dict]:
    return [
        {
            "artifact_id": part.artifact_id,
            "artifact_type": part.artifact_type,
            "title": part.title,
            "resource_type": part.artifact_type,
            "resource_id": part.artifact_id,  # legacy chip expects the artifact record ID
        }
        for part in parts
        if isinstance(part, ArtifactPart)
    ]


async def build_human_admit_payload(
    db: AsyncSession,
    *,
    request: ChatRequest,
    user: UserDTO,
    thread_id: str | None,
) -> HumanAdmitPayload:
    from apps.tenant_app_service.chat.application.chat_attachments import resolve_pending_media

    inputs = IngressMapper.normalize(request)
    if not inputs:
        return HumanAdmitPayload(request.message.content, None)
    artifacts = await resolve_artifacts(
        db, user, [part.artifact_id for part in inputs if isinstance(part, ArtifactPartInput)]
    )
    parts: list[ContentPart] = []
    media_ids: dict[UUID, str] = {}
    for part in inputs:
        if isinstance(part, MediaPartInput):
            if thread_id is None:
                raise ValidationError("Create a thread before attaching media")
            media = await resolve_pending_media(db, user=user, thread_id=thread_id, part=part)
            parts.append(media)
            media_ids[part.media_id] = str(part.media_id)
        elif isinstance(part, ArtifactPartInput):
            parts.append(artifacts[part.artifact_id][0])
        else:
            parts.append(part)
    display = "\n".join(
        part.text
        if isinstance(part, TextPart)
        else f"[{part.title if isinstance(part, ArtifactPart) else part.filename}]"
        for part in parts
    )
    metadata = {"content_parts": [part.model_dump(mode="json", exclude_none=True) for part in parts]}
    chips = artifact_chips(parts)
    if chips:
        metadata["attached_artifacts"] = chips
    return HumanAdmitPayload(display, metadata, tuple(media_ids.values()), artifacts)
