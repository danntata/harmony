"""asset_class on analyses, signals, reports (FX-A)

Revision ID: 0011
Revises: 0010
Create Date: 2026-07-15

"""
import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

TABLES = ("analyses", "signals", "reports")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(
            table,
            sa.Column("asset_class", sa.String(10), nullable=False,
                      server_default="equity"),
        )
        op.create_index(f"ix_{table}_asset_class", table, ["asset_class"])


def downgrade() -> None:
    for table in TABLES:
        op.drop_index(f"ix_{table}_asset_class", table_name=table)
        op.drop_column(table, "asset_class")
