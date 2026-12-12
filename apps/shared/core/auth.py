"""Authentication utilities and dependencies."""

import re
from collections.abc import Iterable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.config import get_settings
from apps.shared.auth.membership_access import login_blocked_reason
from apps.shared.authz.ta_permissions import TenantAppPermissions as Permissions
from apps.shared.authz.ta_rbac import role_has_permission
from apps.shared.common.domain.actor import ActorContext
from apps.shared.infra.db.base_repository import BaseRepository
from apps.shared.infra.db.models import TenantMembership, User
from apps.shared.infra.db.session import app_db_session, get_db
from apps.shared.infra.logging import get_logger
from apps.shared.report.workspace_asset_cookie import (
    capability_allows_chart_access,
    capability_allows_document_access,
    chart_id_from_image_path,
    decode_report_workspace_asset_token,
    document_id_from_image_path,
    iter_report_embed_capability_tokens,
    report_id_from_workspace_asset_path,
    report_workspace_asset_cookie_value,
)
from apps.shared.schemas.tenant import TenantDTO, tenant_config_dict_to_dto
from apps.shared.schemas.user import UserDTO
from apps.shared.tenant.repository import TenantRepository

logger = get_logger(__name__)

# HTTP Bearer token security scheme (optional to allow cookie fallback)
security = HTTPBearer(auto_error=False)

AUTH_COOKIE_NAME = "access_token"


def set_access_token_cookie(response, token: str) -> None:
    """Set HttpOnly access token cookie using environment-aware security flags."""
    settings = get_settings()
    max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        max_age=max_age,
        path="/",
    )


# Allow cookie auth fallback for browser navigation (iframes, img/script/link) without Bearer.
_COOKIE_AUTH_GET_PATHS: tuple[re.Pattern[str], ...] = (
    # Live app entry, embed, and static assets under /apps/{id}/{env}/...
    re.compile(r"^(/api)?/apps/\d+/[A-Za-z0-9_-]+/(entry|embed|.+\.[A-Za-z0-9]+)$"),
    # Workbench workspace explorer iframe preview (owner).
    re.compile(r"^(/api)?/user-workspace/preview/.+$"),
    # Published workspace-backed report assets (ACL in handler).
    re.compile(r"^(/api)?/reports/\d+/workspace/.+$"),
    # Chart and document images referenced from markdown or HTML.
    re.compile(r"^(/api)?/charts/\d+/image\.[a-zA-Z0-9]+$"),
    re.compile(r"^(/api)?/documents/\d+/images/.+$"),
)
# Allow cookie auth for v1 data API routes used by the embedded SDK.
_COOKIE_AUTH_DATA_PATH = re.compile(r"^(/api)?/apps/v1/\d+/[A-Za-z0-9_-]+/data/(query|mutate|import)$")


def _allow_cookie_auth(request: Request) -> bool:
    """Allow cookie fallback on allowlisted read/render routes (natural browser loads)."""
    path = request.url.path
    method = request.method.upper()
    if method == "GET" and any(pattern.match(path) for pattern in _COOKIE_AUTH_GET_PATHS):
        return True
    if method == "POST" and _COOKIE_AUTH_DATA_PATH.match(path):
        return True
    return False


async def _user_dto_for_ids(
    db: AsyncSession,
    *,
    user_id: int,
    tenant_id: int,
    credentials_exception: HTTPException,
) -> UserDTO:
    user_repo = BaseRepository(User, db)
    db_user = await user_repo.get_by_id(user_id)
    if not db_user or db_user.tenant_id != tenant_id:
        raise credentials_exception

    membership_result = await db.execute(
        select(TenantMembership).where(
            TenantMembership.tenant_id == tenant_id,
            TenantMembership.user_id == user_id,
        )
    )
    membership = membership_result.scalar_one_or_none()
    if not membership:
        raise credentials_exception

    blocked = login_blocked_reason(
        membership_status=membership.status,
        account_status=db_user.status,
    )
    if blocked:
        raise credentials_exception

    tenant = await TenantRepository(db).get_by_id(tenant_id)
    if not tenant:
        raise credentials_exception

    timezone_pref: str | None = None
    if isinstance(db_user.preferences, dict):
        maybe_timezone = db_user.preferences.get("timezone_iana")
        if isinstance(maybe_timezone, str):
            timezone_pref = maybe_timezone

    return UserDTO(
        id=user_id,
        username=db_user.username,
        role=db_user.role,
        tenant_id=tenant_id,
        tenant_name=tenant.name,
        timezone_iana=timezone_pref,
    )


async def _resolve_user_from_report_capability_cookies(
    request: Request,
    db: AsyncSession,
    *,
    credentials_exception: HTTPException,
) -> UserDTO | None:
    path = request.url.path
    if not _allow_cookie_auth(request):
        return None

    report_id = report_id_from_workspace_asset_path(path)
    if report_id is not None:
        raw_asset_cookie = report_workspace_asset_cookie_value(request.cookies, report_id=report_id)
        if raw_asset_cookie:
            decoded = decode_report_workspace_asset_token(raw_asset_cookie, expected_report_id=report_id)
            if decoded:
                asset_tenant_id, asset_user_id = decoded
                return await _user_dto_for_ids(
                    db,
                    user_id=asset_user_id,
                    tenant_id=asset_tenant_id,
                    credentials_exception=credentials_exception,
                )

    chart_id = chart_id_from_image_path(path)
    if chart_id is not None:
        for capability_token in iter_report_embed_capability_tokens(request.cookies):
            decoded = capability_allows_chart_access(capability_token, chart_id=chart_id)
            if decoded:
                asset_tenant_id, asset_user_id = decoded
                return await _user_dto_for_ids(
                    db,
                    user_id=asset_user_id,
                    tenant_id=asset_tenant_id,
                    credentials_exception=credentials_exception,
                )

    document_id = document_id_from_image_path(path)
    if document_id is not None:
        for capability_token in iter_report_embed_capability_tokens(request.cookies):
            decoded = capability_allows_document_access(capability_token, document_id=document_id)
            if decoded:
                asset_tenant_id, asset_user_id = decoded
                return await _user_dto_for_ids(
                    db,
                    user_id=asset_user_id,
                    tenant_id=asset_tenant_id,
                    credentials_exception=credentials_exception,
                )
    return None


async def _resolve_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
    db: AsyncSession,
) -> UserDTO:
    """Load and validate the current user using an already-open session."""
    settings = get_settings()
    token: str | None = None
    if credentials and credentials.credentials:
        token = credentials.credentials
    elif _allow_cookie_auth(request):
        raw_cookie = request.cookies.get(AUTH_COOKIE_NAME)
        if raw_cookie:
            token = raw_cookie.strip()
            if token.lower().startswith("bearer "):
                token = token[7:].strip()

    unauthenticated_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        capability_user = await _resolve_user_from_report_capability_cookies(
            request,
            db,
            credentials_exception=credentials_exception,
        )
        if capability_user is not None:
            return capability_user
        raise unauthenticated_exception

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = payload.get("user_id")
        username = payload.get("sub")
        role = payload.get("role")
        tenant_id = payload.get("tenant_id")
        tenant_name = payload.get("tenant_name")

        if (
            not isinstance(user_id, int)
            or not isinstance(username, str)
            or not username.strip()
            or not isinstance(role, str)
            or not role.strip()
            or not isinstance(tenant_id, int)
            or not isinstance(tenant_name, str)
            or not tenant_name.strip()
        ):
            logger.warning("Token missing or invalid required fields")
            raise credentials_exception

        user_repo = BaseRepository(User, db)
        db_user = await user_repo.get_by_id(user_id)
        if not db_user or db_user.tenant_id != tenant_id:
            logger.warning("Token user not found or tenant mismatch: user_id=%s tenant_id=%s", user_id, tenant_id)
            raise credentials_exception

        membership_result = await db.execute(
            select(TenantMembership).where(
                TenantMembership.tenant_id == tenant_id,
                TenantMembership.user_id == user_id,
            )
        )
        membership = membership_result.scalar_one_or_none()
        if not membership:
            logger.warning("Token membership not found: user_id=%s tenant_id=%s", user_id, tenant_id)
            raise credentials_exception

        blocked = login_blocked_reason(
            membership_status=membership.status,
            account_status=db_user.status,
        )
        if blocked:
            logger.warning(
                "Token user access blocked: user_id=%s tenant_id=%s reason=%s",
                user_id,
                tenant_id,
                blocked,
            )
            raise credentials_exception

        if db_user.username != username:
            logger.warning(
                "Token username mismatch: user_id=%s token_sub=%s db_username=%s",
                user_id,
                username,
                db_user.username,
            )
            raise credentials_exception

        if db_user.role != role:
            logger.warning(
                "Token role mismatch: user_id=%s tenant_id=%s token_role=%s db_role=%s",
                user_id,
                tenant_id,
                role,
                db_user.role,
            )
            raise credentials_exception

        tenant = await TenantRepository(db).get_by_id(tenant_id)
        if not tenant:
            logger.warning("Token tenant not found: tenant_id=%s", tenant_id)
            raise credentials_exception

        if tenant.name != tenant_name:
            logger.warning(
                "Token tenant_name mismatch: tenant_id=%s token_name=%s db_name=%s",
                tenant_id,
                tenant_name,
                tenant.name,
            )
            raise credentials_exception

        timezone_pref: str | None = None
        if isinstance(db_user.preferences, dict):
            maybe_timezone = db_user.preferences.get("timezone_iana")
            if isinstance(maybe_timezone, str):
                timezone_pref = maybe_timezone

        return UserDTO(
            id=user_id,
            username=db_user.username,
            role=db_user.role,
            tenant_id=tenant_id,
            tenant_name=tenant.name,
            timezone_iana=timezone_pref,
        )

    except JWTError as e:
        logger.warning(f"JWT validation failed: {e}")
        raise credentials_exception


async def _ensure_permission(db: AsyncSession, current_user: UserDTO, required_permissions: list[str]) -> UserDTO:
    for required in required_permissions:
        has_permission = await role_has_permission(
            db=db,
            tenant_id=current_user.tenant_id,
            role_key=current_user.role,
            permission=required,
        )
        if has_permission:
            return current_user

    logger.warning(
        f"User {current_user.username} (tenant={current_user.tenant_id}, role={current_user.role}) "
        "attempted to access endpoint requiring permissions: "
        f"{required_permissions}"
    )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Insufficient permissions.",
    )


def _required_permissions(permission: str | Iterable[str]) -> list[str]:
    required_permissions = [permission] if isinstance(permission, str) else list(permission)
    if not required_permissions:
        raise ValueError("require_permission() requires at least one permission")
    return required_permissions


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> UserDTO:
    """Extract and verify current user from JWT token.

    Uses Depends(get_db). FastAPI keeps that yielded session open until the
    response is sent. Fine for short CRUD routes that already hold a request
    session. Long-running routes must use require_permission_released() instead.

    Args:
        credentials: HTTP Bearer token credentials

    Returns:
        User object with username, role, tenant_id, and tenant_name

    Raises:
        HTTPException: If token is invalid or expired
    """
    return await _resolve_current_user(request, credentials, db)


def require_role(allowed_roles: list[str]):
    """Dependency factory to check if user has required role.

    Args:
        allowed_roles: List of roles that are allowed

    Returns:
        Dependency function that validates user role
    """

    def role_checker(current_user: UserDTO = Depends(get_current_user)) -> UserDTO:
        """Check if current user has required role.

        Args:
            current_user: Current authenticated user

        Returns:
            User object if authorized

        Raises:
            HTTPException: If user doesn't have required role
        """
        if current_user.role not in allowed_roles:
            logger.warning(
                f"User {current_user.username} with role {current_user.role} "
                f"attempted to access endpoint requiring roles: {allowed_roles}"
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required roles: {allowed_roles}",
            )
        return current_user

    return role_checker


def require_permission(permission: str | Iterable[str]):
    """Dependency factory to check if user has at least one required permission.

    Uses Depends(get_db) via get_current_user. FastAPI keeps that session open
    until the response is sent. Use require_permission_released() on routes that
    wait on warehouse or other external I/O after auth.
    """
    required_permissions = _required_permissions(permission)

    async def permission_checker(
        current_user: UserDTO = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> UserDTO:
        return await _ensure_permission(db, current_user, required_permissions)

    return permission_checker


def require_permission_released(permission: str | Iterable[str]):
    """Authorize without Depends(get_db).

    Do not use Depends(get_db) here. FastAPI does not resume a yielded
    get_db dependency until the response is sent, so the pool connection
    would stay checked out across any later warehouse or network wait.
    This dependency opens a short app_db_session, resolves user + permission,
    and closes the session before the route handler runs.
    """
    required_permissions = _required_permissions(permission)

    async def permission_checker(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(security),
    ) -> UserDTO:
        async with app_db_session() as db:
            current_user = await _resolve_current_user(request, credentials, db)
            return await _ensure_permission(db, current_user, required_permissions)

    return permission_checker


def require_tenant_admin():
    """New admin-only dependency based on permissions."""
    return require_permission(Permissions.TENANT_ADMIN)


async def get_current_tenant(
    current_user: UserDTO = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TenantDTO:
    """Get the current tenant DTO.

    Args:
        current_user: Current authenticated user
        db: Database session

    Returns:
        TenantDTO for the current tenant context
    """
    tenant = await TenantRepository(db).get_by_id(current_user.tenant_id)
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tenant {current_user.tenant_id} not found",
        )

    config = tenant_config_dict_to_dto(tenant.config if isinstance(tenant.config, dict) else None)

    return TenantDTO(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        description=tenant.description or "",
        config=config,
    )


def actor_context_from_user(user: UserDTO) -> ActorContext:
    """Map authenticated API user to application-layer actor context."""
    return ActorContext(
        tenant_id=user.tenant_id,
        user_id=user.id,
        user_role=user.role,
    )
