"""timeframe + as-of anchoring on analyses/signals; watchlist auto-analyze

Revision ID: 0013
Revises: 0012
Create Date: 2026-07-15

"""
import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analyses", sa.Column("timeframe", sa.String(4),
                                        nullable=False, server_default="1d"))
    op.add_column("analyses", sa.Column("as_of_at", sa.DateTime(timezone=True)))
    op.add_column("signals", sa.Column("timeframe", sa.String(4),
                                       nullable=False, server_default="1d"))
    op.add_column("signals", sa.Column("as_of_at", sa.DateTime(timezone=True)))
    op.add_column("watchlist_items", sa.Column("timeframe", sa.String(4),
                                               nullable=False, server_default="1d"))
    op.add_column("watchlist_items", sa.Column("auto_analyze", sa.Boolean,
                                               nullable=False, server_default="false"))
    op.add_column("analyses", sa.Column("source", sa.String(10),
                                        nullable=False, server_default="manual"))
    # candle-close scheduler idempotency: one AUTO analysis per anchor
    # (manual re-runs of the same candle stay allowed)
    op.create_index(
        "uq_analyses_auto_anchor", "analyses",
        ["tenant_id", "ticker", "timeframe", "as_of_at"],
        unique=True,
        postgresql_where=sa.text("as_of_at IS NOT NULL AND source = 'auto'"),
    )


def downgrade() -> None:
    op.drop_index("uq_analyses_auto_anchor", table_name="analyses")
    op.drop_column("analyses", "source")
    op.drop_column("watchlist_items", "auto_analyze")
    op.drop_column("watchlist_items", "timeframe")
    op.drop_column("signals", "as_of_at")
    op.drop_column("signals", "timeframe")
    op.drop_column("analyses", "as_of_at")
    op.drop_column("analyses", "timeframe")
