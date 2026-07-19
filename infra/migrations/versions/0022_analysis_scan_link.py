"""analyses.scan_id: link scan-escalated analyses to their scan (SIH-C)

Revision ID: 0022
Revises: 0021
Create Date: 2026-07-18

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "analyses",
        sa.Column("scan_id", UUID(as_uuid=True),
                  sa.ForeignKey("scan_runs.id", ondelete="SET NULL")),
    )
    op.create_index("ix_analyses_scan_id", "analyses", ["scan_id"])


def downgrade() -> None:
    op.drop_index("ix_analyses_scan_id", table_name="analyses")
    op.drop_column("analyses", "scan_id")
