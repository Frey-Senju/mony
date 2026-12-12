"""Agent API Fase 1: agent_operations, agent_proposals, audit_log actor columns.

Revision ID: 20261212_0013
Revises: 20261126_0012
Create Date: 2026-12-12

Idempotent by inspection: production (Vercel serverless) has no automatic
Alembic step, so the agent routes also ensure this schema on first use.
Running this migration before or after that is a no-op for existing objects.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261212_0013"
down_revision = "20261126_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())

    if "agent_operations" not in tables:
        op.create_table(
            "agent_operations",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "api_key_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("api_keys.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("idempotency_key", sa.String(200), nullable=False),
            sa.Column("operation", sa.String(80), nullable=False),
            sa.Column("payload_hash", sa.String(64), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="completed"),
            sa.Column("result", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.UniqueConstraint("user_id", "idempotency_key", name="uq_agent_operations_user_key"),
        )
        op.create_index(
            "idx_agent_operations_user_created", "agent_operations", ["user_id", "created_at"]
        )

    if "agent_proposals" not in tables:
        op.create_table(
            "agent_proposals",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "api_key_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("api_keys.id", ondelete="SET NULL"),
                nullable=True,
            ),
            sa.Column("kind", sa.String(40), nullable=False, server_default="transaction"),
            sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("source", sa.String(60), nullable=True),
            sa.Column("confidence", sa.Numeric(4, 2), nullable=True),
            sa.Column("dedup_hash", sa.String(64), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
        )
        op.create_index("idx_agent_proposals_user_status", "agent_proposals", ["user_id", "status"])
        op.create_index(
            "idx_agent_proposals_user_dedup", "agent_proposals", ["user_id", "dedup_hash"]
        )

    if "audit_log" in tables:
        columns = {column["name"] for column in inspector.get_columns("audit_log")}
        if "actor_type" not in columns:
            op.add_column(
                "audit_log",
                sa.Column(
                    "actor_type",
                    sa.String(16),
                    nullable=False,
                    server_default="user",
                ),
            )
        if "api_key_id" not in columns:
            op.add_column(
                "audit_log",
                sa.Column("api_key_id", postgresql.UUID(as_uuid=True), nullable=True),
            )
            op.create_foreign_key(
                "fk_audit_log_api_key_id",
                "audit_log",
                "api_keys",
                ["api_key_id"],
                ["id"],
                ondelete="SET NULL",
            )
        if "idempotency_key" not in columns:
            op.add_column(
                "audit_log", sa.Column("idempotency_key", sa.String(200), nullable=True)
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "audit_log" in tables:
        columns = {column["name"] for column in inspector.get_columns("audit_log")}
        for column in ("idempotency_key", "api_key_id", "actor_type"):
            if column in columns:
                op.drop_column("audit_log", column)
    if "agent_proposals" in tables:
        op.drop_table("agent_proposals")
    if "agent_operations" in tables:
        op.drop_table("agent_operations")
