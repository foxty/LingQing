"""Allow tenant speech and vision model profiles; defaults remain opt-in JSON fields."""

import sqlalchemy as sa
from alembic import op

revision = "094_media_model_profiles"
down_revision = "093_chat_media_assets"
branch_labels = None
depends_on = None

_TABLE = "llm_model_profiles"
_CHECK = "ck_llm_model_profiles_category"


def upgrade() -> None:
    op.drop_constraint(_CHECK, _TABLE, type_="check")
    op.create_check_constraint(_CHECK, _TABLE, "category IN ('llm', 'embedding', 'stt', 'vision')")


def downgrade() -> None:
    # Don't silently delete tenant configuration on rollback.
    if op.get_bind().scalar(sa.text("SELECT 1 FROM llm_model_profiles WHERE category IN ('stt', 'vision') LIMIT 1")):
        raise RuntimeError("Clear speech and vision defaults and remove their profiles before downgrading.")
    op.drop_constraint(_CHECK, _TABLE, type_="check")
    op.create_check_constraint(_CHECK, _TABLE, "category IN ('llm', 'embedding')")
