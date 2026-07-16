"""automation_cohorts: gated scheduled paper execution (VT-C)

Revision ID: 0016
Revises: 0015
Create Date: 2026-07-16

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "automation_cohorts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("instrument", sa.String(20), nullable=False),
        sa.Column("timeframe", sa.String(4), nullable=False, server_default="1d"),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("max_auto_per_day", sa.Integer, nullable=False, server_default="3"),
        sa.Column("risk_pct", sa.Numeric(5, 2), nullable=False, server_default="0.5"),
        sa.Column("window_start_h", sa.Integer),
        sa.Column("window_end_h", sa.Integer),
        sa.Column("created_by", UUID(as_uuid=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "instrument", "timeframe",
                            name="uq_automation_cohort"),
    )
    op.execute("ALTER TABLE automation_cohorts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE automation_cohorts FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON automation_cohorts
        FOR ALL
        USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
        """
    )
    op.execute(
        """
        DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON automation_cohorts TO harmony_app;
        END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("automation_cohorts")
