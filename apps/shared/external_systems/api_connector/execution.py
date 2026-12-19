"""Data plane: runtime external API execution for API connectors.

Does not depend on integration packs, OpenAPI import, or connector admin flows.
Committed DB rows and ``runtime.load_api_connector_execution_context`` are the
handoff from control plane.

Supports multiple authentication types:
- none: No authentication
- api_key: Static API key in header
- bearer: Bearer token in Authorization header
- basic: HTTP Basic Auth
- custom: Session-based auth with automatic login flow
  * Logs in to obtain session tokens
  * Extracts tokens from response using configured paths
  * Injects tokens into request headers
  * Caches tokens to avoid repeated logins

Shared State Architecture:
    Token caching, rate limiting, and concurrency control use a module-level
    singleton (_SharedExecutionState) that persists across HTTP requests.
    This ensures state is shared even though ApiConnectorExecutionService
    instances are created per-request.

    Current: In-memory singleton (works for single-process dev)
    Future: Migrate to Redis for multi-worker/multi-pod deployments
    See: _SharedExecutionState docstring for migration guide
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from time import monotonic
from typing import Any, TypedDict

from apps.shared.common.domain.actor import ActorContext
from apps.shared.common.exceptions import IntegrationNotConnectedError, ResourceNotFoundError, ValidationError
from apps.shared.external_systems.api_connector.adapters import operation_entity_to_domain
from apps.shared.external_systems.api_connector.constants import (
    AUTH_TYPE_CUSTOM,
    REQUEST_ENCODING_FORM,
    REQUEST_ENCODING_JSON,
)
from apps.shared.external_systems.api_connector.domain import ApiConnectorDomain, RequestEncoding
from apps.shared.external_systems.api_connector.http_body import BinaryHttpBody
from apps.shared.external_systems.api_connector.outbound_errors import user_message_for_outbound_validation
from apps.shared.external_systems.api_connector.outbound_url_policy import (
    assert_connector_relative_path,
    assert_rendered_path_under_template,
    build_connector_absolute_url,
    outbound_profile_for_connector,
)
from apps.shared.external_systems.api_connector.repository import ApiConnectorRepository, ApiOperationIndexRepository
from apps.shared.external_systems.api_connector.response_body import parse_operation_response_contract
from apps.shared.external_systems.api_connector.runtime import load_api_connector_execution_context
from apps.shared.external_systems.api_connector.schemas import ApiOperationCallParameters
from apps.shared.external_systems.domain.ports import UserIntegrationAuthPort
from apps.shared.external_systems.domain.types import CREDENTIAL_MODE_USER
from apps.shared.infra.egress.transport import outbound_http_request
from apps.shared.infra.logging import get_logger
from apps.shared.tenant.egress_policy import TenantEgressConfig, tenant_egress_from_config
from apps.shared.tenant.repository import TenantRepository

logger = get_logger(__name__)

API_CONNECTOR_MAX_BINARY_BYTES = 15_000_000


@dataclass
class ApiExecutionResult:
    status_code: int
    body: Any
    headers: dict[str, str]
    elapsed_ms: float
    error: str | None = None


@dataclass
class _TokenBucketState:
    rate_per_second: float
    capacity: int
    tokens: float
    last_refill_at: float
    lock: asyncio.Lock


# Per-user custom-auth session tokens: (tenant_id, user_id, connector_id)
ConnectorSessionCacheKey = tuple[int, int, int]


class ConnectorSessionCacheEntry(TypedDict):
    tokens: dict[str, Any]
    expires_at: float


class _SharedExecutionState:
    """Shared state for API connector execution across all service instances.

    This singleton maintains state that must persist across HTTP requests:
    - Token cache: Avoid repeated login calls for session-based auth
    - Rate limiters: Enforce rate limits across all requests
    - Concurrency limits: Control concurrent requests per connector

    NOTE: This is an in-memory singleton that works for single-process deployments.
    For multi-worker/multi-pod deployments (Gunicorn, Kubernetes), this should be
    migrated to Redis or another distributed cache.

    TODO: Migrate to Redis for production deployments
    - Token cache: Redis with TTL (key: "connector:{id}:tokens")
    - Rate limiting: Redis Lua scripts for atomic token bucket
    - Concurrency: Redis distributed locks or RedisSemaphore
    """

    def __init__(self):
        self._token_cache: dict[ConnectorSessionCacheKey, ConnectorSessionCacheEntry] = {}
        # Rate limiters: (tenant_id, connector_id) -> _TokenBucketState
        self._rate_limiters: dict[tuple[int, int], _TokenBucketState] = {}
        # Concurrency limits: (tenant_id, connector_id) -> Semaphore
        self._concurrency_limits: dict[tuple[int, int], asyncio.Semaphore] = {}
        # Lock for state modifications
        self._state_lock = asyncio.Lock()


# Module-level singleton - shared across all ApiConnectorExecutionService instances
_shared_execution_state = _SharedExecutionState()


class ApiConnectorExecutionService:
    """Execute indexed API operations with auth injection and ABAC checks.

    Handles authentication flows including automatic session management for
    custom auth types. Maintains token cache to minimize login calls.
    """

    def __init__(
        self,
        tenant_id: int,
        db_session,
        *,
        user_integration_auth: UserIntegrationAuthPort | None = None,
    ):
        self.tenant_id = tenant_id
        self.db_session = db_session
        self.connector_repo = ApiConnectorRepository(db_session)
        self.operation_repo = ApiOperationIndexRepository(db_session)
        self._user_integration_auth = user_integration_auth

        # Use shared state singleton (persists across HTTP requests)
        # NOTE: For multi-worker deployments, migrate _shared_execution_state to Redis
        self._token_cache = _shared_execution_state._token_cache
        self._rate_limiters = _shared_execution_state._rate_limiters
        self._concurrency_limits = _shared_execution_state._concurrency_limits
        self._state_lock = _shared_execution_state._state_lock

    async def execute_operation_for_actor(
        self,
        *,
        operation_uid: str,
        actor: ActorContext,
        parameters: ApiOperationCallParameters | None,
    ) -> ApiExecutionResult:
        row = await self.operation_repo.get_by_uid_and_tenant(operation_uid, self.tenant_id)
        if not row:
            raise ResourceNotFoundError(f"Api operation not found: {operation_uid}")
        return await self._execute_operation(operation_entity_to_domain(row), actor, parameters)

    async def execute_operation_by_id_for_actor(
        self,
        *,
        operation_id: int,
        actor: ActorContext,
        parameters: ApiOperationCallParameters | None,
    ) -> ApiExecutionResult:
        row = await self.operation_repo.get_by_id_and_tenant(operation_id, self.tenant_id)
        if not row:
            raise ResourceNotFoundError(f"Api operation not found: {operation_id}")
        return await self._execute_operation(operation_entity_to_domain(row), actor, parameters)

    async def _execute_operation(
        self,
        operation,
        actor: ActorContext,
        parameters: ApiOperationCallParameters | None,
    ) -> ApiExecutionResult:
        ctx = await load_api_connector_execution_context(
            tenant_id=self.tenant_id,
            db_session=self.db_session,
            actor=actor,
            operation=operation,
            user_integration_auth=self._user_integration_auth,
        )
        operation_domain = ctx.operation_domain
        connector_domain = ctx.connector_domain
        tenant_egress = await self._load_tenant_egress_config()
        allow_internal_traffic = connector_domain.allow_internal_traffic

        start = monotonic()
        concurrency_guard: asyncio.Semaphore | None = None
        try:
            runtime_parameters = parameters or ApiOperationCallParameters()
            response_contract = parse_operation_response_contract(operation_domain.response_schema)
            path = self._render_path(operation_domain.path_template, runtime_parameters.path)
            full_url = build_connector_absolute_url(connector_domain.base_url, path)
            headers = await self._build_headers(
                connector_domain,
                runtime_parameters.header,
                actor=actor,
            )
            request_encoding = self._request_encoding(operation_domain, connector_domain)
            query = self._coerce_http_query_params(runtime_parameters.query)
            body = runtime_parameters.body
            if body and request_encoding == REQUEST_ENCODING_FORM:
                headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
            concurrency_guard = await self._acquire_concurrency_guard(connector_domain)
            await self._apply_rate_limit(connector_domain)

            binary_media_download = response_contract.expects_binary_body()
            follow_redirects = connector_domain.execution_rules.follow_redirects
            status_code, response_headers, payload = await self._send_with_retry(
                connector=connector_domain,
                tenant_egress=tenant_egress,
                method=operation_domain.method,
                url=full_url,
                headers=headers,
                query=query,
                body=body,
                follow_redirects=follow_redirects,
                binary_media_download=binary_media_download,
            )
            execution_error = self._execution_error(connector_domain, status_code, payload)
            return ApiExecutionResult(
                status_code=status_code,
                body=payload,
                headers=response_headers,
                elapsed_ms=(monotonic() - start) * 1000,
                error=execution_error,
            )
        except IntegrationNotConnectedError:
            raise
        except ValidationError as exc:
            logger.warning("API connector outbound validation failed", exc_info=exc)
            return ApiExecutionResult(
                status_code=0,
                body=None,
                headers={},
                elapsed_ms=(monotonic() - start) * 1000,
                error=user_message_for_outbound_validation(exc, allow_internal_traffic=allow_internal_traffic),
            )
        except Exception as exc:
            logger.exception("API execution failed")
            return ApiExecutionResult(
                status_code=0,
                body=None,
                headers={},
                elapsed_ms=(monotonic() - start) * 1000,
                error=str(exc),
            )
        finally:
            if concurrency_guard is not None:
                concurrency_guard.release()

    async def _load_tenant_egress_config(self) -> TenantEgressConfig:
        tenant = await TenantRepository(self.db_session).get_by_id(self.tenant_id)
        raw_config = tenant.config if tenant and isinstance(tenant.config, dict) else None
        return tenant_egress_from_config(raw_config)

    async def _send_with_retry(
        self,
        *,
        connector: ApiConnectorDomain,
        tenant_egress: TenantEgressConfig,
        method: str,
        url: str,
        headers: dict[str, str],
        query: dict[str, Any],
        body: Any,
        follow_redirects: bool = False,
        binary_media_download: bool = False,
    ) -> tuple[int, dict[str, str], Any]:
        policy = connector.rate_policy
        max_retries = policy.max_retries
        retry_on_status = policy.retry_on_status_set()
        retry_backoff_ms = policy.retry_backoff_ms
        timeout_ms = policy.timeout_ms

        for attempt in range(max_retries + 1):
            try:
                status_code, response_headers, payload = await self._send_http_request(
                    connector=connector,
                    tenant_egress=tenant_egress,
                    method=method,
                    url=url,
                    headers=headers,
                    query=query,
                    body=body,
                    timeout_ms=timeout_ms,
                    follow_redirects=follow_redirects,
                    binary_media_download=binary_media_download,
                )
                if attempt < max_retries and status_code in retry_on_status:
                    await asyncio.sleep(self._retry_delay_seconds(retry_backoff_ms, attempt))
                    continue
                return status_code, response_headers, payload
            except Exception:
                if attempt >= max_retries:
                    raise
                await asyncio.sleep(self._retry_delay_seconds(retry_backoff_ms, attempt))

        raise ValidationError("API execution retry loop failed unexpectedly")

    async def _acquire_concurrency_guard(self, connector: ApiConnectorDomain) -> asyncio.Semaphore | None:
        max_concurrent = connector.rate_policy.max_concurrent_requests
        if max_concurrent <= 0:
            return None

        key = (connector.id, max_concurrent)
        async with self._state_lock:
            semaphore = self._concurrency_limits.get(key)
            if semaphore is None:
                semaphore = asyncio.Semaphore(max_concurrent)
                self._concurrency_limits[key] = semaphore
        await semaphore.acquire()
        return semaphore

    async def _apply_rate_limit(self, connector: ApiConnectorDomain) -> None:
        rate_per_second = connector.rate_policy.max_requests_per_second
        if rate_per_second <= 0:
            return

        capacity = connector.rate_policy.burst_size_value()
        key = (connector.id, capacity)
        async with self._state_lock:
            bucket = self._rate_limiters.get(key)
            if bucket is None:
                bucket = _TokenBucketState(
                    rate_per_second=rate_per_second,
                    capacity=capacity,
                    tokens=float(capacity),
                    last_refill_at=monotonic(),
                    lock=asyncio.Lock(),
                )
                self._rate_limiters[key] = bucket

        while True:
            async with bucket.lock:
                now = monotonic()
                elapsed = max(now - bucket.last_refill_at, 0.0)
                if elapsed > 0:
                    bucket.tokens = min(bucket.capacity, bucket.tokens + elapsed * bucket.rate_per_second)
                    bucket.last_refill_at = now

                if bucket.tokens >= 1:
                    bucket.tokens -= 1
                    return

                wait_seconds = (1 - bucket.tokens) / bucket.rate_per_second
            await asyncio.sleep(max(wait_seconds, 0.001))

    @staticmethod
    def _retry_delay_seconds(retry_backoff_ms: int, attempt: int) -> float:
        return (retry_backoff_ms * (2**attempt)) / 1000

    async def _get_or_refresh_session_tokens(
        self,
        connector: ApiConnectorDomain,
        *,
        actor: ActorContext | None = None,
    ) -> dict[str, str]:
        """Obtain session tokens via login flow for custom auth.

        Flow:
        1. Check token cache - return cached tokens if valid
        2. Call login endpoint with credentials from extra_config
        3. Extract tokens from response using token_extraction paths
        4. Cache tokens with expiry time
        5. Return extracted tokens

        Args:
            connector: API connector domain model with already-decrypted auth_config

        Returns:
            Dictionary of extracted tokens (e.g., {"token": "...", "session_id": "..."})

        Raises:
            ValidationError: If login fails or tokens cannot be extracted
        """
        login_config = connector.get_login_config()
        if not login_config:
            return {}

        # Check cache first (tokens valid for TTL by default)
        now = monotonic()
        cache_key = (self.tenant_id, actor.user_id if actor else 0, connector.id)
        cached = self._token_cache.get(cache_key)
        if cached and cached.get("expires_at", 0) > now:
            logger.info(
                f"Using cached tokens for connector={connector.id}, user={cache_key[1]}, "
                f"expires_at={cached['expires_at']:.0f}"
            )
            return cached["tokens"]

        # Build login URL and payload using domain methods
        assert_connector_relative_path(login_config.login_endpoint, field="login_endpoint")
        login_url = build_connector_absolute_url(connector.base_url, login_config.login_endpoint)
        tenant_egress = await self._load_tenant_egress_config()
        login_method = login_config.login_method.upper()
        login_payload = connector.build_login_payload()

        # Determine query vs body based on method
        query_params = login_payload if login_method == "GET" else {}
        body = login_payload if login_method == "POST" else None

        # Reuse _send_http_request for consistent behavior (timeout, error handling, etc.)
        status_code, response_headers, login_response = await self._send_http_request(
            connector=connector,
            tenant_egress=tenant_egress,
            method=login_method,
            url=login_url,
            headers={"Content-Type": "application/json"},
            query=query_params,
            body=body,
        )

        if status_code != 200:
            error_msg = f"Login failed with status {status_code}"
            if isinstance(login_response, str):
                error_msg += f": {login_response[:500]}"
            raise ValidationError(error_msg)

        logger.debug(f"Login response received, status: {status_code}, response preview: {str(login_response)[:500]}")

        # Extract tokens using domain method
        tokens = connector.extract_tokens_from_response(login_response)

        # Cache tokens with expiry
        expires_at = now + login_config.token_ttl_seconds
        self._token_cache[cache_key] = {"tokens": tokens, "expires_at": expires_at}

        logger.info(
            f"Session tokens obtained and cached for connector={connector.id}, now={now}, expires_at={expires_at}"
        )
        return tokens

    @classmethod
    def _binary_body_from_bytes(cls, raw: bytes, content_type: str) -> BinaryHttpBody:
        if len(raw) > API_CONNECTOR_MAX_BINARY_BYTES:
            raise ValidationError(
                f"Binary response exceeds limit ({API_CONNECTOR_MAX_BINARY_BYTES} bytes).",
                details={"byte_length": len(raw)},
            )
        return BinaryHttpBody(
            content_type=content_type or "application/octet-stream",
            data=raw,
        )

    async def _send_http_request(
        self,
        *,
        connector: ApiConnectorDomain,
        tenant_egress: TenantEgressConfig,
        method: str,
        url: str,
        headers: dict[str, str],
        query: dict[str, Any],
        body: Any,
        timeout_ms: int = 10_000,
        follow_redirects: bool = False,
        binary_media_download: bool = False,
    ) -> tuple[int, dict[str, str], Any]:
        profile = outbound_profile_for_connector(
            allow_internal_traffic=connector.allow_internal_traffic,
            tenant_egress=tenant_egress,
        )
        binary_read_mode = "force" if binary_media_download else "auto"
        status_code, response_headers, payload = await outbound_http_request(
            profile=profile,
            method=method,
            url=url,
            headers=headers,
            query=query,
            body=body,
            timeout_ms=timeout_ms,
            follow_redirects=follow_redirects,
            binary_read_mode=binary_read_mode,
        )
        if isinstance(payload, bytes):
            content_type = response_headers.get("Content-Type", "")
            payload = self._binary_body_from_bytes(payload, content_type)
        return status_code, response_headers, payload

    @staticmethod
    def _request_encoding(operation, connector: ApiConnectorDomain) -> RequestEncoding:
        """Prefer the operation's OpenAPI media type, then connector fallback."""
        request_schema = operation.request_schema or {}
        request_body = request_schema.get("requestBody") if isinstance(request_schema, dict) else None
        content = request_body.get("content") if isinstance(request_body, dict) else None
        if isinstance(content, dict):
            if "application/x-www-form-urlencoded" in content:
                return REQUEST_ENCODING_FORM
            if "application/json" in content:
                return REQUEST_ENCODING_JSON
        return connector.execution_rules.default_request_encoding

    @classmethod
    def _execution_error(cls, connector: ApiConnectorDomain, status_code: int, payload: Any) -> str | None:
        if not 200 <= status_code < 300:
            return f"External API returned HTTP {status_code}"

        rules = connector.execution_rules
        if not rules.success_json_path:
            return None
        actual = cls._json_path_value(payload, rules.success_json_path)
        if actual == rules.success_value:
            return None
        detail = cls._json_path_value(payload, rules.error_json_path) if rules.error_json_path else None
        return str(detail or f"Response field {rules.success_json_path!r} did not indicate success")

    @staticmethod
    def _json_path_value(payload: Any, path: str) -> Any:
        current = payload
        for part in path.split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current

    async def _build_headers(
        self,
        connector: ApiConnectorDomain,
        extra_headers: dict[str, Any],
        *,
        actor: ActorContext | None = None,
    ) -> dict[str, str]:
        """Build HTTP headers for API request based on authentication type.

        For custom auth (AUTH_TYPE_CUSTOM) with login flow:
        - Performs automatic login to get tokens
        - Extracts tokens from login response
        - Substitutes placeholders in request_headers with actual token values
        - Caches tokens to avoid repeated logins

        For other auth types (api_key, bearer, basic, none):
        - Delegates to domain model's build_headers() method

        Args:
            connector: API connector domain model with already-decrypted auth_config
            extra_headers: Additional headers from operation call parameters

        Returns:
            Dictionary of HTTP headers to include in API request
        """
        # Custom auth with login flow needs runtime token substitution; otherwise use domain headers.
        auth_config = connector.auth_config
        if connector.auth_type == AUTH_TYPE_CUSTOM and auth_config.login_endpoint:
            tokens = await self._get_or_refresh_session_tokens(
                connector,
                actor=actor if connector.credential_mode == CREDENTIAL_MODE_USER else None,
            )
            headers = {"User-Agent": "LingQing-ApiConnector/1.0"}
            headers.update({str(k): str(v) for k, v in (extra_headers or {}).items()})
            headers.update(connector.build_custom_headers_with_tokens(tokens))
            return headers

        return connector.build_headers(extra_headers)

    @staticmethod
    def _coerce_http_query_params(query: dict[str, Any] | None) -> dict[str, Any]:
        """Aiohttp query values must be str, int, or float (not bool)."""
        if not query:
            return {}
        coerced: dict[str, Any] = {}
        for key, value in query.items():
            if value is None:
                continue
            if isinstance(value, bool):
                coerced[key] = "true" if value else "false"
            elif isinstance(value, (int, float, str)):
                coerced[key] = value
            else:
                coerced[key] = str(value)
        return coerced

    @staticmethod
    def _render_path(path_template: str, path_params: dict[str, Any]) -> str:
        assert_connector_relative_path(path_template, field="path_template")
        rendered = path_template
        for key, value in (path_params or {}).items():
            rendered = rendered.replace("{" + key + "}", str(value))
        if "{" in rendered or "}" in rendered:
            raise ValidationError("Missing required path parameters")
        assert_connector_relative_path(rendered, field="path")
        assert_rendered_path_under_template(path_template, rendered)
        return rendered
