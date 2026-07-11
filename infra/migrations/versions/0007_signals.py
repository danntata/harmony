"""signals table with RLS

Revision ID: 0007
Revises: 0006
Create Date: 2026-07-11

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "signals",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("analysis_id", UUID(as_uuid=True),
                  sa.ForeignKey("analyses.id", ondelete="CASCADE"),
                  nullable=False, unique=True),
        sa.Column("ticker", sa.String(20), nullable=False, index=True),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("rating", sa.Integer, nullable=False),
        sa.Column("confidence", sa.Numeric(4, 3)),
        sa.Column("entry_low", sa.Numeric(14, 4)),
        sa.Column("entry_high", sa.Numeric(14, 4)),
        sa.Column("stop_loss", sa.Numeric(14, 4)),
        sa.Column("take_profit", sa.Numeric(14, 4)),
        sa.Column("position_size_pct", sa.Numeric(5, 2)),
        sa.Column("reasoning", sa.Text, nullable=False, server_default=""),
        sa.Column("risk_factors", JSONB, nullable=False, server_default="[]"),
        sa.Column("horizon", sa.String(40)),
        sa.Column("price_at_signal", sa.Numeric(14, 4)),
        sa.Column("status", sa.String(15), nullable=False,
                  server_default="active", index=True),
        sa.Column("notified_entry", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("notified_stop", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("close_price", sa.Numeric(14, 4)),
        sa.Column("realized_move_pct", sa.Numeric(8, 4)),
        sa.Column("outcome", sa.String(10)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.execute("ALTER TABLE signals ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE signals FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON signals
        FOR ALL
        USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
        """
    )
    op.execute(
        """
        DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON signals TO harmony_app;
        END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("signals")
