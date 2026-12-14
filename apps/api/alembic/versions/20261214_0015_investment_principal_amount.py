"""Investment positions: principal amount (valor aplicado) for yield math.

Revision ID: 20261214_0015
Revises: 20261214_0014
Create Date: 2026-12-14

Fixed-income positions synced from Pluggy carry `amountOriginal` (amount
originally invested). Storing it per position lets the portfolio compute
the accrued income (balance - principal) instead of valuing cost == balance
and showing zero yield. Idempotent by inspection, same pattern as
20261214_0014. Production also ensures the column lazily at runtime
(``ensure_investment_principal_schema``), since Vercel has no Alembic step.
"""

from alembic import op
import sqlalchemy as sa

revision = "20261214_0015"
down_revision = "20261214_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("investment_assets")}
    if "principal_amount" not in columns:
        op.add_column(
            "investment_assets",
            sa.Column("principal_amount", sa.Numeric(18, 2), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("investment_assets")}
    if "principal_amount" in columns:
        op.drop_column("investment_assets", "principal_amount")
