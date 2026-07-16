"""execution_configs + paper_orders + paper_positions (VT-B, paper only)

Revision ID: 0015
Revises: 0014
Create Date: 2026-07-16

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

TABLES = ("execution_configs", "paper_orders", "paper_positions")


def upgrade() -> None:
    op.create_table(
        "execution_configs",
        sa.Column("tenant_id", UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("broker", sa.String(30), nullable=False, server_default="stub"),
        sa.Column("account_ref", sa.String(80)),
        sa.Column("encrypted_token", sa.LargeBinary),
        sa.Column("token_last4", sa.String(4)),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("mandate", JSONB, nullable=False, server_default="{}"),
        sa.Column("halted", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("halted_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.create_table(
        "paper_orders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("signal_id", UUID(as_uuid=True),
                  sa.ForeignKey("signals.id", ondelete="SET NULL")),
        sa.Column("idempotency_key", sa.String(64), nullable=False, unique=True),
        sa.Column("broker", sa.String(30), nullable=False),
        sa.Column("instrument", sa.String(20), nullable=False, index=True),
        sa.Column("direction", sa.String(4), nullable=False),
        sa.Column("units", sa.Numeric(14, 2), nullable=False),
        sa.Column("reference_price", sa.Numeric(18, 6)),
        sa.Column("stop_loss", sa.Numeric(18, 6)),
        sa.Column("take_profit", sa.Numeric(18, 6)),
        sa.Column("risk_pct", sa.Numeric(5, 2)),
        sa.Column("status", sa.String(12), nullable=False, server_default="placed"),
        sa.Column("broker_txn_id", sa.String(60)),
        sa.Column("fill_price", sa.Numeric(18, 6)),
        sa.Column("reject_reason", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()"), index=True),
    )
    op.create_table(
        "paper_positions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("signal_id", UUID(as_uuid=True),
                  sa.ForeignKey("signals.id", ondelete="SET NULL")),
        sa.Column("order_id", UUID(as_uuid=True),
                  sa.ForeignKey("paper_orders.id", ondelete="SET NULL")),
        sa.Column("instrument", sa.String(20), nullable=False, index=True),
        sa.Column("direction", sa.String(4), nullable=False),
        sa.Column("units", sa.Numeric(14, 2), nullable=False),
        sa.Column("entry_price", sa.Numeric(18, 6), nullable=False),
        sa.Column("stop_loss", sa.Numeric(18, 6)),
        sa.Column("take_profit", sa.Numeric(18, 6)),
        sa.Column("status", sa.String(8), nullable=False,
                  server_default="open", index=True),
        sa.Column("close_price", sa.Numeric(18, 6)),
        sa.Column("close_reason", sa.String(20)),
        sa.Column("realized_pnl", sa.Numeric(14, 2)),
        sa.Column("unrealized_pnl", sa.Numeric(14, 2)),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
    )
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation ON {table}
            FOR ALL
            USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
            WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
            """
        )
        op.execute(
            f"""
            DO $$ BEGIN
            IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO harmony_app;
            END IF;
            END $$;
            """
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
