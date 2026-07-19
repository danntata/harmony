"""scan_runs: strategy-first market scans (SIH-B)

Revision ID: 0021
Revises: 0020
Create Date: 2026-07-18

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scan_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("spec_id", UUID(as_uuid=True),
                  sa.ForeignKey("strategy_specs.id", ondelete="SET NULL")),
        sa.Column("spec_title", sa.String(120), nullable=False, server_default=""),
        sa.Column("universe", JSONB, nullable=False, server_default="[]"),
        sa.Column("status", sa.String(12), nullable=False,
                  server_default="queued", index=True),
        sa.Column("progress_done", sa.Integer, nullable=False, server_default="0"),
        sa.Column("progress_total", sa.Integer, nullable=False, server_default="0"),
        sa.Column("results", JSONB),
        sa.Column("top_k", sa.Integer, nullable=False, server_default="5"),
        sa.Column("error", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.execute("ALTER TABLE scan_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE scan_runs FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON scan_runs
        FOR ALL
        USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
        """
    )
    op.execute(
        """
        DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON scan_runs TO harmony_app;
        END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("scan_runs")
