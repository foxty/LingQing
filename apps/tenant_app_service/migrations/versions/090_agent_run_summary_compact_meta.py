"""Add compact_meta JSON on agent_run_summaries for in-run observability.

Revision ID: 090_run_summary_compact_meta
Revises: 089_drop_pack_ref_unique
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# Alembic stores version_num in VARCHAR(32); keep revision id <= 32 chars.
revision = "090_run_summary_compact_meta"
down_revision = "089_drop_pack_ref_unique"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "agent_run_summaries",
        sa.Column("compact_meta", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_run_summaries", "compact_meta")
