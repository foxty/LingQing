"""Store private, thread-scoped chat media.

Revision ID: 093_chat_media_assets
Revises: 092_user_memory_framework
"""

import sqlalchemy as sa
from alembic import op

revision = "093_chat_media_assets"
down_revision = "092_user_memory_framework"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "media_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("thread_id", sa.String(255), nullable=False),
        sa.Column("active_thread_id", sa.String(255), sa.ForeignKey("chat_threads.id", ondelete="SET NULL")),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("pinned_message_id", sa.String(255)),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("mime_type", sa.String(127), nullable=False),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_ref", sa.String(640), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("processing_status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("artifact", sa.JSON()),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("cleanup_retry_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
        ),
    )
    op.create_index("idx_media_assets_thread", "media_assets", ["tenant_id", "thread_id"])
    op.create_index("idx_media_assets_live_thread", "media_assets", ["active_thread_id"])
    op.create_index(
        "idx_media_assets_expiring",
        "media_assets",
        ["tenant_id", "expires_at", "id"],
        postgresql_where=sa.text("pinned_message_id IS NULL AND expires_at IS NOT NULL"),
    )
    op.create_index(
        "idx_media_assets_deleted",
        "media_assets",
        ["tenant_id", "cleanup_retry_at", "id"],
        postgresql_where=sa.text("active_thread_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("media_assets")
