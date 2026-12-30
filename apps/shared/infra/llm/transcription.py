"""OpenAI-compatible transcription using a resolved tenant model snapshot."""

import math
from urllib.parse import urlsplit

import aiohttp

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress import OutboundHttpProfile, outbound_http_request
from apps.shared.infra.egress.errors import OutboundPolicyError
from apps.shared.infra.egress.user_messages import clarify_media_outbound_error
from apps.shared.llm_providers.domain import ResolvedModelConfig


async def transcribe_audio(
    model: ResolvedModelConfig,
    data: bytes,
    filename: str,
    mime_type: str,
    *,
    profile: OutboundHttpProfile | None = None,
) -> tuple[str, float | None]:
    """Send one multipart upload. Never surface provider response bodies in failures."""
    url = f"{model.api_base.rstrip('/')}/audio/transcriptions"
    form = aiohttp.FormData()
    form.add_field("model", model.model_id)
    form.add_field("file", data, filename=filename, content_type=mime_type)
    headers = {"Authorization": f"Bearer {model.api_key}"} if model.api_key else {}
    try:
        # The egress transport logs the destination URL. Credentials belong in
        # the authorization header, never in the configured base URL.
        base = urlsplit(model.api_base)
        if base.username is not None or base.query or base.fragment:
            raise ValidationError("The STT API base must not contain credentials, a query or a fragment")
        status, _, payload = await outbound_http_request(
            profile=profile or OutboundHttpProfile(),
            method="POST",
            url=url,
            headers=headers,
            query={},
            body=form,
            timeout_ms=120_000,
        )
    except OutboundPolicyError as exc:
        raise clarify_media_outbound_error(exc) from exc
    except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
        raise ValidationError("Audio transcription request failed") from exc

    if not 200 <= status < 300:
        raise ValidationError(f"Audio transcription failed (HTTP {status})")
    if not isinstance(payload, dict) or not isinstance(payload.get("text"), str):
        raise ValidationError("Audio transcriber returned an invalid result")
    duration = payload.get("duration")
    if type(duration) not in {int, float} or not math.isfinite(duration) or duration < 0:
        duration = None
    return payload["text"], duration
