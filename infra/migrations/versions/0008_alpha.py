"""alpha vs SPY on closed signals

Revision ID: 0008
Revises: 0007
Create Date: 2026-07-11

"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("signals", sa.Column("alpha_vs_spy", sa.Numeric(8, 4)))


def downgrade() -> None:
    op.drop_column("signals", "alpha_vs_spy")
