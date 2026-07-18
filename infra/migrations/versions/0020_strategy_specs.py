"""strategy_specs: Strategy Ingestion Hub extracted knowledge (SIH-A)

Revision ID: 0020
Revises: 0019
Create Date: 2026-07-18

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "strategy_specs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("user_id", UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("source_kind", sa.String(12), nullable=False),
        sa.Column("source_filename", sa.String(200)),
        sa.Column("summary", sa.Text, nullable=False, server_default=""),
        sa.Column("key_levels", JSONB, nullable=False, server_default="[]"),
        sa.Column("entry_logic", sa.String(30), nullable=False,
                  server_default="discretionary"),
        sa.Column("confirmation", sa.String(30)),
        sa.Column("direction_bias", sa.String(30)),
        sa.Column("applicable_classes", JSONB, nullable=False, server_default="[]"),
        sa.Column("applicable_sessions", JSONB, nullable=False, server_default="[]"),
        sa.Column("rr_target", sa.Numeric(6, 2)),
        sa.Column("raw_concepts", JSONB, nullable=False, server_default="{}"),
        sa.Column("extraction_mode", sa.String(10), nullable=False,
                  server_default="stub"),
        sa.Column("extraction_confidence", sa.Numeric(4, 2)),
        sa.Column("needs_review", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.execute("ALTER TABLE strategy_specs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE strategy_specs FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON strategy_specs
        FOR ALL
        USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
        """
    )
    op.execute(
        """
        DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON strategy_specs TO harmony_app;
        END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("strategy_specs")
