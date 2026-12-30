"""Open Finance credit-card bills (faturas) synced from Pluggy /bills.

Revision ID: 20261230_0016
Revises: 20261214_0015
Create Date: 2026-12-30

Stores one row per provider bill (due date + purchase window derived
from creditCardMetadata.billId tags) so the display-month resolver can
assign a card purchase to the month its real invoice is due, instead of
a fixed closing-day profile. Idempotent by inspection, same pattern as
20261214_0015. Production (Vercel, no Alembic step) creates the table
lazily via ``utils.display_month.ensure_card_bills_schema``.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

revision = "20261230_0016"
down_revision = "20261214_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "of_card_bills" not in inspector.get_table_names():
        op.create_table(
            "of_card_bills",
            sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", PG_UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("linked_account_id", PG_UUID(as_uuid=True), sa.ForeignKey("of_linked_accounts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("mony_account_id", PG_UUID(as_uuid=True), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("external_bill_id", sa.String(200), nullable=False),
            sa.Column("due_date", sa.Date(), nullable=True),
            sa.Column("total_amount", sa.Numeric(15, 2), nullable=True),
            sa.Column("minimum_payment_amount", sa.Numeric(15, 2), nullable=True),
            sa.Column("window_start", sa.Date(), nullable=True),
            sa.Column("window_end", sa.Date(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("linked_account_id", "external_bill_id", name="uq_of_card_bills_linked_bill"),
        )
        op.create_index(
            "idx_of_card_bills_user_account", "of_card_bills", ["user_id", "mony_account_id"]
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "of_card_bills" in inspector.get_table_names():
        op.drop_table("of_card_bills")
