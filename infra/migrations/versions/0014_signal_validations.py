"""signal_validations: VT second opinions + composite conviction (VT-A)

Revision ID: 0014
Revises: 0013
Create Date: 2026-07-16

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "signal_validations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("signal_id", UUID(as_uuid=True),
                  sa.ForeignKey("signals.id", ondelete="CASCADE"),
                  nullable=False, unique=True),
        sa.Column("status", sa.String(15), nullable=False,
                  server_default="pending", index=True),
        # pending | validated | failed | unavailable
        sa.Column("vt_run_id", sa.String(80)),
        sa.Column("cache_key", sa.String(64), index=True),
        sa.Column("cache_hit", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("validated_against_at", sa.DateTime(timezone=True)),
        sa.Column("win_rate", sa.Numeric(5, 4)),
        sa.Column("expectancy", sa.Numeric(10, 4)),
        sa.Column("max_drawdown_pct", sa.Numeric(8, 4)),
        sa.Column("mc_confidence", sa.Numeric(5, 4)),
        sa.Column("benchmark_excess", sa.Numeric(10, 4)),
        sa.Column("walk_forward", JSONB),
        sa.Column("artifacts", JSONB, nullable=False, server_default="{}"),
        sa.Column("conviction_score", sa.Numeric(5, 4)),
        sa.Column("conviction_components", JSONB, nullable=False, server_default="{}"),
        sa.Column("formula_version", sa.String(10)),
        sa.Column("error", sa.Text),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.execute("ALTER TABLE signal_validations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE signal_validations FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON signal_validations
        FOR ALL
        USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
        """
    )
    op.execute(
        """
        DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON signal_validations TO harmony_app;
        END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("signal_validations")
