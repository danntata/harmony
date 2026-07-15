"""hardening: TOTP MFA fields + per-tenant data retention

Revision ID: 0010
Revises: 0009
Create Date: 2026-07-12

"""
import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("mfa_secret", sa.LargeBinary))  # AES-GCM
    op.add_column("users", sa.Column("mfa_enabled", sa.Boolean,
                                     nullable=False, server_default="false"))
    op.add_column("tenant_settings",
                  sa.Column("retention_days", sa.Integer))  # null = keep forever


def downgrade() -> None:
    op.drop_column("tenant_settings", "retention_days")
    op.drop_column("users", "mfa_enabled")
    op.drop_column("users", "mfa_secret")
