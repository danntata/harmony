"""admin panel: tenant LLM config, provider keys, templates, audit log

Revision ID: 0006
Revises: 0005
Create Date: 2026-07-11

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

NEW_RLS_TABLES = ("tenant_llm_configs", "tenant_provider_keys",
                  "notification_templates", "audit_log")


def upgrade() -> None:
    op.create_table(
        "tenant_llm_configs",
        sa.Column("tenant_id", UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("llm_provider", sa.String(30), nullable=False, server_default="anthropic"),
        sa.Column("deep_think_llm", sa.String(80), nullable=False,
                  server_default="claude-fable-5"),
        sa.Column("quick_think_llm", sa.String(80), nullable=False,
                  server_default="claude-haiku-4-5-20251001"),
        sa.Column("max_debate_rounds", sa.Integer, nullable=False, server_default="2"),
        sa.Column("monthly_spend_cap_usd", sa.Numeric(10, 2)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.create_table(
        "tenant_provider_keys",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("encrypted_key", sa.LargeBinary, nullable=False),  # AES-GCM
        sa.Column("key_last4", sa.String(4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.UniqueConstraint("tenant_id", "provider", name="uq_provider_key_per_tenant"),
    )
    op.create_table(
        "notification_templates",
        sa.Column("tenant_id", UUID(as_uuid=True),
                  sa.ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("notif_type", sa.String(40), primary_key=True),
        sa.Column("title_tmpl", sa.Text, nullable=False),
        sa.Column("body_tmpl", sa.Text, nullable=False),
        sa.Column("updated_by", UUID(as_uuid=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )
    op.create_table(  # immutable: INSERT-only grant, no UPDATE/DELETE
        "audit_log",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("actor_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("target", JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
    )

    for table in NEW_RLS_TABLES:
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
        """
        DO $$ BEGIN
        IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'harmony_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON tenant_llm_configs,
                tenant_provider_keys, notification_templates TO harmony_app;
            GRANT SELECT, INSERT ON audit_log TO harmony_app;  -- immutable
            GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO harmony_app;
        END IF;
        END $$;
        """
    )


def downgrade() -> None:
    for table in NEW_RLS_TABLES:
        op.drop_table(table)
