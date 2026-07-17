"""signals.operator_status + operator_notes (FIN-B)

Revision ID: 0019
Revises: 0018
Create Date: 2026-07-17

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("signals", sa.Column("operator_status", sa.String(15)))
    op.create_table(
        "operator_notes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("signal_id", UUID(as_uuid=True),
                  sa.ForeignKey("signals.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("author", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(15), nullable=False, server_default="note"),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.execute("ALTER TABLE operator_notes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE operator_notes FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation ON operator_notes
        FOR ALL
        USING (tenant_id = current_setting('app.tenant_id', true)::uuid)
        WITH CHECK (tenant_id = current_setting('app.tenant_id', true)::uuid)
        """
    )
    op.execute(
        """
        DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON operator_notes TO harmony_app;
        END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("operator_notes")
    op.drop_column("signals", "operator_status")
