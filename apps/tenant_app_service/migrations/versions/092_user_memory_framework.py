"""Thread playbook, user-learning watermark, and user_memories (memory phase 2).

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
    op.add_column(
        "thread_summaries",
        sa.Column(
            "user_learning_through_trigger_message_id",
            sa.String(length=255),
            nullable=True,
            comment="Newest human trigger whose evidence has been processed for user memory promotion",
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

    # Playbook-centric thread memory: backfill narrative from legacy summary_content, then drop the column.
    op.execute(
        sa.text(
            """
            UPDATE thread_summaries
            SET operational_playbook = (
                COALESCE(operational_playbook::jsonb, '{}'::jsonb)
                || jsonb_build_object(
                    'schema_version', 2,
                    'narrative',
                    left(
                        COALESCE(operational_playbook::jsonb->>'narrative', summary_content),
                        800
                    )
                )
            )
            WHERE summary_content IS NOT NULL
              AND btrim(summary_content) <> ''
              AND (
                operational_playbook IS NULL
                OR operational_playbook::jsonb->>'narrative' IS NULL
                OR btrim(operational_playbook::jsonb->>'narrative') = ''
              )
            """
        )
    )
    op.drop_column("thread_summaries", "summary_content")


def downgrade() -> None:
    op.add_column(
        "thread_summaries",
        sa.Column(
            "summary_content",
            sa.Text(),
            nullable=True,
            comment="Thread summary text (legacy; playbook narrative is canonical)",
        ),
    )
    op.execute(
        sa.text(
            """
            UPDATE thread_summaries
            SET summary_content = left(COALESCE(operational_playbook::jsonb->>'narrative', ''), 10000)
            WHERE summary_content IS NULL
            """
        )
    )
    op.alter_column("thread_summaries", "summary_content", nullable=False)

    op.drop_index(
        "uq_user_memories_active_hash",
        table_name="user_memories",
        postgresql_where=sa.text("status = 'active'"),
    )
    op.drop_index("idx_user_memories_tenant_user_hash", table_name="user_memories")
    op.drop_index("idx_user_memories_tenant_user_status", table_name="user_memories")
    op.drop_table("user_memories")
    op.drop_column("thread_summaries", "user_learning_through_trigger_message_id")
    op.drop_column("thread_summaries", "operational_playbook")
