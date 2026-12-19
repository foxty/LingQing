"""Operation response contract (pack schema) and JSON-safe API body shaping."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from apps.shared.external_systems.api_connector.http_body import BinaryHttpBody

ResponseBodyMode = Literal["auto", "json", "text", "binary"]

_BINARY_MIME_FRAGMENTS = (
    "octet-stream",
    "spreadsheetml",
    "wordprocessingml",
    "presentationml",
    "pdf",
    "zip",
)

BINARY_BODY_KIND = "binary"


@dataclass(frozen=True)
class OperationResponseContract:
    body_mode: ResponseBodyMode = "auto"

    def expects_binary_body(self) -> bool:
        return self.body_mode == "binary"


def _content_map_implies_binary(content: dict[str, Any]) -> bool:
    for media_type, descriptor in content.items():
        if not isinstance(descriptor, dict):
            continue
        schema = descriptor.get("schema")
        if isinstance(schema, dict) and schema.get("format") == "binary":
            return True
        mt = media_type.lower()
        if any(fragment in mt for fragment in _BINARY_MIME_FRAGMENTS):
            return True
    return False


def _content_map_has_text(content: dict[str, Any]) -> bool:
    return any(str(k).lower().startswith("text/") for k in content)


def _infer_body_mode_from_schema(schema: dict[str, Any]) -> ResponseBodyMode:
    if schema.get("format") == "binary":
        return "binary"
    content = schema.get("content")
    if isinstance(content, dict) and content:
        has_binary = _content_map_implies_binary(content)
        has_text = _content_map_has_text(content)
        if has_binary and not has_text:
            return "binary"
        if has_text and not has_binary:
            return "text"
        if has_binary and has_text:
            return "auto"
    return "auto"


def parse_operation_response_contract(
    response_schema: dict[str, Any] | None,
) -> OperationResponseContract:
    schema = response_schema if isinstance(response_schema, dict) else {}
    body_mode = _infer_body_mode_from_schema(schema)
    return OperationResponseContract(body_mode=body_mode)


def binary_body_metadata(body: BinaryHttpBody) -> dict[str, Any]:
    return {
        "kind": BINARY_BODY_KIND,
        "content_type": body.content_type,
        "byte_length": len(body.data),
    }


def body_for_json_api(body: Any) -> Any:
    if isinstance(body, BinaryHttpBody):
        return binary_body_metadata(body)
    return body
