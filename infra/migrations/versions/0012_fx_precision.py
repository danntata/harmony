"""widen signal price columns for FX precision (FX-A)

Numeric(14,4) truncates the 5th FX decimal (1.08523 → 1.0852).

Revision ID: 0012
Revises: 0011
Create Date: 2026-07-15

"""
import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

COLUMNS = ("entry_low", "entry_high", "stop_loss", "take_profit",
           "price_at_signal", "close_price")


def upgrade() -> None:
    for col in COLUMNS:
        op.alter_column("signals", col, type_=sa.Numeric(18, 6))


def downgrade() -> None:
    for col in COLUMNS:
        op.alter_column("signals", col, type_=sa.Numeric(14, 4))
