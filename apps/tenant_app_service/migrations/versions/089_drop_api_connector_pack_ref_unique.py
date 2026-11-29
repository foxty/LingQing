"""Allow multiple API connectors per pack line within a tenant.

Revision ID: 089_drop_api_connector_pack_ref_unique
Revises: 088_api_connector_installed_pack_version
Create Date: 2026-11-29
"""

from typing import Sequence, Union

from alembic import op

revision: str = "089_drop_pack_ref_unique"
down_revision: Union[str, None] = "088_api_connector_pack_ver"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint("uq_api_connectors_tenant_pack_ref", "api_connectors", type_="unique")
    op.create_index("idx_api_connectors_tenant_pack_ref", "api_connectors", ["tenant_id", "pack_ref"])


def downgrade() -> None:
    op.drop_index("idx_api_connectors_tenant_pack_ref", table_name="api_connectors")
    op.create_unique_constraint(
        "uq_api_connectors_tenant_pack_ref",
        "api_connectors",
        ["tenant_id", "pack_ref"],
    )