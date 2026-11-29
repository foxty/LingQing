"""Cross-cutting leaves: pure helpers with no I/O and no EnvConfig."""

from apps.shared.common.exceptions import (
    AuthenticationError,
    AuthorizationError,
    DomainException,
    DuplicateResourceError,
    IntegrationNotConnectedError,
    InternalServiceError,
    ResourceNotFoundError,
    SQLPreviewError,
    ThreadBusyError,
    ValidationError,
)

__all__ = [
    "AuthenticationError",
    "AuthorizationError",
    "DomainException",
    "DuplicateResourceError",
    "IntegrationNotConnectedError",
    "InternalServiceError",
    "ResourceNotFoundError",
    "SQLPreviewError",
    "ThreadBusyError",
    "ValidationError",
]
