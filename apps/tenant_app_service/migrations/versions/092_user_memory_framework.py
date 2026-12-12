"""Thread operational_playbook and user_memories for agent memory phase 2.

Revision ID: 092_user_memory_framework
Revises: 091_allow_internal_traffic
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "092_user_memory_framework"
down_revision = "091_allow_internal_traffic"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "thread_summaries",
        sa.Column(
            "operational_playbook",
            sa.JSON(),
            nullable=True,
            comment="Structured thread operational playbook for agent guidance",
        ),
    )
    op.create_table(
        "user_memories",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("structured", sa.JSON(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("source", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_user_memories_tenant_user_status",
        "user_memories",
        ["tenant_id", "user_id", "status"],
    )
    op.create_index(
        "idx_user_memories_tenant_user_hash",
        "user_memories",
        ["tenant_id", "user_id", "content_hash"],
    )
    op.create_index(
        "uq_user_memories_active_hash",
        "user_memories",
        ["tenant_id", "user_id", "content_hash"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_user_memories_active_hash",
        table_name="user_memories",
        postgresql_where=sa.text("status = 'active'"),
    )
    op.drop_index("idx_user_memories_tenant_user_hash", table_name="user_memories")
    op.drop_index("idx_user_memories_tenant_user_status", table_name="user_memories")
    op.drop_table("user_memories")
    op.drop_column("thread_summaries", "operational_playbook")
