"""Resource-type registry for ACL share management (control plane `/acl-shares`)."""

from dataclasses import dataclass
from typing import Any

from apps.shared.authz.ta_permissions import TenantAppPermissions as Permissions
from apps.shared.common.domain.types import (
    RESOURCE_TYPE_AGENT,
    RESOURCE_TYPE_API_CONNECTOR,
    RESOURCE_TYPE_APP,
    RESOURCE_TYPE_DASHBOARD,
    RESOURCE_TYPE_DATA_SOURCE,
    RESOURCE_TYPE_DOCUMENT_COLLECTION,
    RESOURCE_TYPE_REPORT,
    RESOURCE_TYPE_SCHEDULED_TASK,
    AclShareResourceType,
)
from apps.shared.infra.db.models import (
    Agent,
    ApiConnector,
    Dashboard,
    DataSource,
    DocumentCollection,
    LiveApp,
    Report,
    ScheduledTask,
)


@dataclass(frozen=True)
class ResourceShareConfig:
    model: Any
    manage_permission: str


RESOURCE_SHARE_CONFIG: dict[AclShareResourceType, ResourceShareConfig] = {
    RESOURCE_TYPE_DOCUMENT_COLLECTION: ResourceShareConfig(
        model=DocumentCollection,
        manage_permission=Permissions.DOCUMENTS_MANAGE,
    ),
    RESOURCE_TYPE_API_CONNECTOR: ResourceShareConfig(
        model=ApiConnector,
        manage_permission=Permissions.API_CONNECTORS_MANAGE,
    ),
    RESOURCE_TYPE_DATA_SOURCE: ResourceShareConfig(
        model=DataSource,
        manage_permission=Permissions.DATA_SOURCES_MANAGE,
    ),
    RESOURCE_TYPE_DASHBOARD: ResourceShareConfig(
        model=Dashboard,
        manage_permission=Permissions.DASHBOARDS_MANAGE,
    ),
    RESOURCE_TYPE_REPORT: ResourceShareConfig(
        model=Report,
        manage_permission=Permissions.REPORTS_MANAGE,
    ),
    RESOURCE_TYPE_SCHEDULED_TASK: ResourceShareConfig(
        model=ScheduledTask,
        manage_permission=Permissions.SCHEDULED_TASKS_MANAGE,
    ),
    RESOURCE_TYPE_APP: ResourceShareConfig(
        model=LiveApp,
        manage_permission=Permissions.APPS_MANAGE,
    ),
    RESOURCE_TYPE_AGENT: ResourceShareConfig(
        model=Agent,
        manage_permission=Permissions.AGENTS_MANAGE,
    ),
}


def get_resource_share_config(resource_type: AclShareResourceType) -> ResourceShareConfig | None:
    return RESOURCE_SHARE_CONFIG.get(resource_type)