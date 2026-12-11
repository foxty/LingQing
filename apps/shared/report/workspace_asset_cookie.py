"""Short-lived cookie capability for workspace report subresources under CSP sandbox."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from jose import JWTError, jwt
from starlette.requests import Request
from starlette.responses import Response

from apps.config import get_settings
from apps.shared.chart.embed import embedded_chart_ids_from_content, path_from_url

_HTML_IMG_SRC_RE = re.compile(r"""<img\b[^>]*\bsrc\s*=\s*["']([^"']+)["']""", re.IGNORECASE)

if TYPE_CHECKING:
    from collections.abc import Mapping

REPORT_WORKSPACE_ASSET_TOKEN_TYPE = "report_workspace_asset"
REPORT_WORKSPACE_ASSET_TTL_MINUTES = 30

_REPORT_WORKSPACE_PATH = re.compile(r"^(/api)?/reports/(?P<report_id>\d+)/workspace/.+$")
_CHART_IMAGE_PATH = re.compile(r"^(/api)?/charts/(?P<chart_id>\d+)/image\.[a-zA-Z0-9]+$")
_DOCUMENT_IMAGE_PATH = re.compile(r"^(/api)?/documents/(?P<document_id>\d+)/images/.+$")

_DOCUMENT_IMAGE_SRC_PATH = re.compile(
    r"^(?:/api)?/documents/(?P<document_id>\d+)/images/",
    re.IGNORECASE,
)


def report_workspace_asset_cookie_name(report_id: int) -> str:
    return f"report_workspace_asset_{report_id}"


def report_workspace_embed_cookie_name(report_id: int) -> str:
    return f"report_workspace_embed_{report_id}"


def report_id_from_workspace_asset_path(path: str) -> int | None:
    match = _REPORT_WORKSPACE_PATH.match(path)
    if not match:
        return None
    return int(match.group("report_id"))


def chart_id_from_image_path(path: str) -> int | None:
    match = _CHART_IMAGE_PATH.match(path)
    if not match:
        return None
    return int(match.group("chart_id"))


def document_id_from_image_path(path: str) -> int | None:
    match = _DOCUMENT_IMAGE_PATH.match(path)
    if not match:
        return None
    return int(match.group("document_id"))


def embedded_document_ids_from_html(html: str) -> list[int]:
    ids: list[int] = []
    seen: set[int] = set()
    for match in _HTML_IMG_SRC_RE.finditer(html):
        src = match.group(1)
        path = path_from_url(src)
        doc_match = _DOCUMENT_IMAGE_SRC_PATH.match(path)
        if doc_match:
            doc_id = int(doc_match.group("document_id"))
            if doc_id not in seen:
                seen.add(doc_id)
                ids.append(doc_id)
    return ids


def capability_grants_from_report_entry(
    *,
    html_bytes: bytes,
    report_metadata: dict | None,
) -> tuple[list[int], list[int]]:
    meta = report_metadata or {}
    chart_ids_raw = meta.get("embedded_chart_ids")
    if isinstance(chart_ids_raw, list):
        chart_ids = [int(x) for x in chart_ids_raw if isinstance(x, (int, str)) and str(x).isdigit()]
    else:
        html_text = html_bytes.decode("utf-8", errors="ignore")
        chart_ids = embedded_chart_ids_from_content(html_text, format="html")
    html_text = html_bytes.decode("utf-8", errors="ignore")
    document_ids = embedded_document_ids_from_html(html_text)
    return chart_ids, document_ids


def issue_report_workspace_asset_token(
    *,
    report_id: int,
    tenant_id: int,
    user_id: int,
    chart_ids: list[int] | None = None,
    document_ids: list[int] | None = None,
) -> str:
    settings = get_settings()
    expires = datetime.now(UTC) + timedelta(minutes=REPORT_WORKSPACE_ASSET_TTL_MINUTES)
    payload = {
        "typ": REPORT_WORKSPACE_ASSET_TOKEN_TYPE,
        "report_id": report_id,
        "tenant_id": tenant_id,
        "user_id": user_id,
        "chart_ids": sorted(set(chart_ids or [])),
        "document_ids": sorted(set(document_ids or [])),
        "exp": expires,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_report_workspace_asset_token(token: str, *, expected_report_id: int) -> tuple[int, int] | None:
    """Return ``(tenant_id, user_id)`` when the capability token is valid for this report."""
    decoded = _decode_capability_payload(token)
    if decoded is None:
        return None
    report_id, tenant_id, user_id, _chart_ids, _document_ids = decoded
    if report_id != expected_report_id:
        return None
    return tenant_id, user_id


def capability_allows_chart_access(token: str, *, chart_id: int) -> tuple[int, int] | None:
    decoded = _decode_capability_payload(token)
    if decoded is None:
        return None
    _report_id, tenant_id, user_id, chart_ids, _document_ids = decoded
    if chart_id not in chart_ids:
        return None
    return tenant_id, user_id


def capability_allows_document_access(token: str, *, document_id: int) -> tuple[int, int] | None:
    decoded = _decode_capability_payload(token)
    if decoded is None:
        return None
    _report_id, tenant_id, user_id, _chart_ids, document_ids = decoded
    if document_id not in document_ids:
        return None
    return tenant_id, user_id


def _decode_capability_payload(token: str) -> tuple[int, int, int, list[int], list[int]] | None:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None
    if payload.get("typ") != REPORT_WORKSPACE_ASSET_TOKEN_TYPE:
        return None
    report_id = payload.get("report_id")
    tenant_id = payload.get("tenant_id")
    user_id = payload.get("user_id")
    if not isinstance(report_id, int) or not isinstance(tenant_id, int) or not isinstance(user_id, int):
        return None
    chart_ids = payload.get("chart_ids") or []
    document_ids = payload.get("document_ids") or []
    if not isinstance(chart_ids, list) or not isinstance(document_ids, list):
        return None
    charts = [int(x) for x in chart_ids if isinstance(x, int)]
    documents = [int(x) for x in document_ids if isinstance(x, int)]
    return report_id, tenant_id, user_id, charts, documents


def cookie_secure_for_request(request: Request | None) -> bool:
    settings = get_settings()
    if settings.AUTH_COOKIE_SECURE:
        return True
    if request is not None and request.url.scheme == "https":
        return True
    return False


def _samesite_for_secure(secure: bool) -> str:
    return "none" if secure else "lax"


def set_report_workspace_asset_cookie(
    response: Response,
    *,
    report_id: int,
    token: str,
    request: Request | None = None,
) -> None:
    """Workspace-relative assets: per-report cookie name and narrowed path."""
    secure = cookie_secure_for_request(request)
    cookie_name = report_workspace_asset_cookie_name(report_id)
    for path in (f"/reports/{report_id}/workspace", f"/api/reports/{report_id}/workspace"):
        response.set_cookie(
            key=cookie_name,
            value=token,
            httponly=True,
            secure=secure,
            samesite=_samesite_for_secure(secure),
            max_age=REPORT_WORKSPACE_ASSET_TTL_MINUTES * 60,
            path=path,
        )


def set_report_workspace_embed_cookie(
    response: Response,
    *,
    report_id: int,
    token: str,
    request: Request | None = None,
) -> None:
    """Charts/document images: same JWT, Path=/ so cross-site subresources receive it."""
    secure = cookie_secure_for_request(request)
    response.set_cookie(
        key=report_workspace_embed_cookie_name(report_id),
        value=token,
        httponly=True,
        secure=secure,
        samesite=_samesite_for_secure(secure),
        max_age=REPORT_WORKSPACE_ASSET_TTL_MINUTES * 60,
        path="/",
    )


def iter_report_embed_capability_tokens(cookies: Mapping[str, str]) -> list[str]:
    prefix = "report_workspace_embed_"
    return [value for name, value in cookies.items() if name.startswith(prefix) and value.strip()]


def report_workspace_asset_cookie_value(cookies: Mapping[str, str], *, report_id: int) -> str | None:
    raw = cookies.get(report_workspace_asset_cookie_name(report_id))
    return raw.strip() if raw else None
