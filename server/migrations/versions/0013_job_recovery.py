"""Add heartbeat and refund metadata for crash-safe async jobs."""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0013_job_recovery"
down_revision = "0012_add_job_owner"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "adaptation_jobs" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("adaptation_jobs")}
    if "heartbeat_at" not in columns:
        op.add_column("adaptation_jobs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    if "refund_amount" not in columns:
        op.add_column("adaptation_jobs", sa.Column("refund_amount", sa.Integer(), nullable=False, server_default="0"))
    if "refund_reference" not in columns:
        op.add_column("adaptation_jobs", sa.Column("refund_reference", sa.String(), nullable=True))
    if "refund_pending" not in columns:
        op.add_column("adaptation_jobs", sa.Column("refund_pending", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("adaptation_jobs", "refund_pending")
    op.drop_column("adaptation_jobs", "refund_reference")
    op.drop_column("adaptation_jobs", "refund_amount")
    op.drop_column("adaptation_jobs", "heartbeat_at")
