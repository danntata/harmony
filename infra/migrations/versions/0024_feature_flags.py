"""tenant_settings.feature_flags: runtime dedupe flags (PS-B)

Revision ID: 0024
Revises: 0023
Create Date: 2026-07-22
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tenant_settings",
        sa.Column("feature_flags", JSONB, nullable=False, server_default="{}"),
    )


def downgrade() -> None:
    op.drop_column("tenant_settings", "feature_flags")
