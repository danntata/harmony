"""alpha_benchmarks: Alpha Zoo bench/compare runs (VT-D)

Revision ID: 0017
Revises: 0016
Create Date: 2026-07-16

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alpha_benchmarks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False, server_default="bench"),
        sa.Column("zoo", sa.String(30)),
        sa.Column("alpha_ids", JSONB),
        sa.Column("universe", sa.String(30), nullable=False),
        sa.Column("period", sa.String(30), nullable=False),
        sa.Column("status", sa.String(12), nullable=False,
                  server_default="queued", index=True),
        sa.Column("vt_job_id", sa.String(40)),
        sa.Column("progress_done", sa.Integer, nullable=False, server_default="0"),
        sa.Column("progress_total", sa.Integer, nullable=False, server_default="0"),
        sa.Column("results", JSONB),
        sa.Column("error", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.execute("ALTER TABLE alpha_benchmarks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE alpha_benchmarks FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON alpha_benchmarks
        FOR ALL
        USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
        """
    )
    op.execute(
        """
        DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON alpha_benchmarks TO harmony_app;
        END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("alpha_benchmarks")
