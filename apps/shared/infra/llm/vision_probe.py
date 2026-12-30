"""Synthetic image check for tenant-configured OpenAI-compatible endpoints."""

import re
from urllib.parse import urlsplit

import aiohttp

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.egress import OutboundHttpProfile, outbound_http_request
from apps.shared.infra.egress.errors import OutboundPolicyError
from apps.shared.infra.egress.user_messages import clarify_media_outbound_error

# Solid blue 64×64 PNG. Bailian requires both dimensions to exceed 10 pixels.
VISION_TEST_IMAGE = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAAeklEQVR4nO3PUQkAIBTAwBfHqIYzlCH8OITB"
    "Atxm7fN1wwUNaEEDWtCAFjSgBQ1oQQNa0IAWNKAFDWhBA1rQgBY0oAUNaEEDWtCAFjSgBQ1oQQNa0IAWNKAFDWhBA1rQgBY0oAUN"
    "aEEDWtCAFjSgBQ1oQQNa0IAWPHYBhCHBWr7y/6wAAAAASUVORK5CYII="
)


async def probe_vision_input(
    *, api_base: str, api_key: str, model_id: str, profile: OutboundHttpProfile | None = None
) -> None:
    """Require an image-dependent answer, not just a 200 from a text-only gateway."""
    if not api_key:
        raise ValidationError("API key is required")
    try:
        base = urlsplit(api_base)
        if base.username is not None or base.query or base.fragment:
            raise ValidationError("The vision API base must not contain credentials, a query or a fragment")
        content = [
            {"type": "text", "text": "What color is this image? Reply with one basic color in English."},
            {"type": "image_url", "image_url": {"url": VISION_TEST_IMAGE}},
        ]
        status, _, payload = await outbound_http_request(
            profile=profile or OutboundHttpProfile(),
            method="POST",
            url=f"{api_base.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            query={},
            body={"model": model_id, "messages": [{"role": "user", "content": content}]},
            timeout_ms=30_000,
        )
    except OutboundPolicyError as exc:
        raise clarify_media_outbound_error(exc) from exc
    except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
        raise ValidationError("Vision connection test failed. Check the endpoint and credentials.") from exc

    if not 200 <= status < 300 or not isinstance(payload, dict) or payload.get("error"):
        raise ValidationError("Vision connection test failed. Check the model, endpoint and credentials.")
    choices = payload.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    message = first.get("message") if isinstance(first, dict) else None
    answer = message.get("content") if isinstance(message, dict) else None
    if not isinstance(answer, str) or not re.search(r"\bblue\b", answer, re.IGNORECASE):
        raise ValidationError("Vision connection test failed. The model did not identify the test image color.")
