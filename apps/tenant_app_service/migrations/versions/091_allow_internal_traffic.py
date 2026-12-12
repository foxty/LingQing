"""Add allow_internal_traffic on api_connectors for private-network outbound.

Revision ID: 091_allow_internal_traffic
Revises: 090_run_summary_compact_meta
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# Alembic stores version_num in VARCHAR(32); keep revision id <= 32 chars.
revision = "091_allow_internal_traffic"
down_revision = "090_run_summary_compact_meta"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "api_connectors",
        sa.Column(
            "allow_internal_traffic",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
            comment="When true, connector may reach private-network targets per tenant egress policy",
        ),
    )


def downgrade() -> None:
    op.drop_column("api_connectors", "allow_internal_traffic")
