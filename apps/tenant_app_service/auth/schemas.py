"""DTOs for auth module.

Note: User model moved to apps.shared.schemas.user
Import from there: from apps.shared.schemas.user import UserDTO
"""

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from apps.shared.schemas.user import UserDTO
from apps.tenant_app_service.auth.user_display_preferences import ALLOWED_DATETIME_FORMATS

AGENT_CONTEXT_BIO_MAX_CHARS = 1000
AGENT_CONTEXT_INSTRUCTIONS_MAX_CHARS = 2000
AGENT_CONTEXT_BIO_HINT = (
    "Optional: your role, team, domain (e.g. finance, data), and how agents should address you."
)
AGENT_CONTEXT_INSTRUCTIONS_HINT = (
    "Optional: tone, language, currency/units, preferred data sources, and topics to avoid."
)


class LoginRequest(BaseModel):
    """Login request model.

    Username format: username@tenant-slug
    Example: "admin@demo"

    For usernames with @ symbols (like emails), append @slug:
    Example: "user@email.com@demo"
    """

    username: str = Field(..., description="Username in format: username@tenant-slug")
    password: str


class LoginResponse(BaseModel):
    """Login response model."""

    access_token: str
    token_type: str
    user: UserDTO


class AgentContextPreferencesDTO(BaseModel):
    """Assistant-facing profile text (``users.preferences.agent_context``)."""

    bio: str | None = Field(
        default=None,
        max_length=AGENT_CONTEXT_BIO_MAX_CHARS,
        description=AGENT_CONTEXT_BIO_HINT,
    )
    agent_instructions: str | None = Field(
        default=None,
        max_length=AGENT_CONTEXT_INSTRUCTIONS_MAX_CHARS,
        description=AGENT_CONTEXT_INSTRUCTIONS_HINT,
    )

    @field_validator("bio", "agent_instructions", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("must be a string")
        stripped = value.strip()
        return stripped or None


class ProfilePreferences(BaseModel):
    """Supported user preferences."""

    timezone_iana: str | None = None
    datetime_format: str | None = None
    agent_context: AgentContextPreferencesDTO = Field(default_factory=AgentContextPreferencesDTO)


class ProfileResponse(BaseModel):
    """User profile response model."""

    id: int
    username: str
    email: str | None
    role: str
    tenant_id: int
    tenant_name: str
    status: str
    last_login_at: str | None
    created_at: str
    updated_at: str
    permissions: list[str]
    preferences: ProfilePreferences


class UpdateProfilePreferencesRequest(BaseModel):
    """Profile preference update payload."""

    timezone_iana: str | None = None
    datetime_format: str | None = None
    agent_context: AgentContextPreferencesDTO | None = None

    @field_validator("timezone_iana")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        candidate = value.strip()
        if not candidate:
            raise ValueError("timezone cannot be empty")
        try:
            ZoneInfo(candidate)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("timezone must be a valid IANA timezone") from exc
        return candidate

    @field_validator("datetime_format")
    @classmethod
    def validate_datetime_format(cls, value: str | None) -> str | None:
        if value is None:
            return None
        candidate = value.strip()
        if not candidate:
            raise ValueError("datetime_format cannot be empty")
        if candidate not in ALLOWED_DATETIME_FORMATS:
            raise ValueError("datetime_format is not supported")
        return candidate


class ChangePasswordRequest(BaseModel):
    """Change password request model."""

    old_password: str = Field(..., description="Current password for verification")
    new_password: str = Field(
        ...,
        min_length=8,
        description="New password (minimum 8 characters, must contain uppercase, lowercase, and number)",
    )
    confirm_password: str = Field(..., description="Confirm new password")


class InviteAcceptRequest(BaseModel):
    """Accept invite request model."""

    token: str = Field(..., description="Invite token")
    password: str = Field(..., description="New password")


class InviteAcceptResponse(BaseModel):
    """Accept invite response model."""

    access_token: str
    token_type: str
    user: UserDTO


class ResetPasswordRequest(BaseModel):
    """Reset password request model."""

    token: str = Field(..., description="Reset token")
    new_password: str = Field(..., description="New password")
