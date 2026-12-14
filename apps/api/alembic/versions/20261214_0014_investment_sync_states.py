"""Automatic investments sync: per-user sync state (debounce + last outcome).

Revision ID: 20261214_0014
Revises: 20261212_0013
Create Date: 2026-12-14

Idempotent by inspection, same pattern as 20261212_0013: running this
migration before or after the table exists is a no-op for existing objects.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261214_0014"
down_revision = "20261212_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "investment_sync_states" not in tables:
        op.create_table(
            "investment_sync_states",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("last_synced_at", sa.DateTime(), nullable=True),
            sa.Column("last_status", sa.String(length=20), nullable=True),
            sa.Column("last_trigger", sa.String(length=20), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("positions_synced", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.UniqueConstraint("user_id", name="uq_investment_sync_states_user"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "investment_sync_states" in tables:
        op.drop_table("investment_sync_states")
