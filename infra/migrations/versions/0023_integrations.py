"""integrations: deployment-level credential registry (PS-A)

Revision ID: 0023
Revises: 0022
Create Date: 2026-07-22

Deliberately GLOBAL (no tenant_id, no RLS): this table replaces `.env`, which
is deployment-scoped — worker consumers (market data, notifications) have no
tenant context when they resolve a vendor key. Access is admin-gated at the
API. Per-tenant credentials stay in the RLS'd TenantProviderKey /
ExecutionConfig tables.
"""
import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integrations",
        sa.Column("slug", sa.String(40), primary_key=True),
        sa.Column("encrypted_value", sa.LargeBinary, nullable=False),
        sa.Column("value_last4", sa.String(4)),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("verify_error", sa.Text),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.execute(
        """
        DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON integrations TO harmony_app;
        END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.drop_table("integrations")
