"""Core application infrastructure.

Provides:
- Authentication and authorization
- Exception handlers for API layer
- Transaction management
- Base service classes
"""

from apps.shared.core.base_service import TenantAwareService

__all__ = [
    "TenantAwareService",
]
