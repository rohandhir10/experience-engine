"""Add owner_id to adaptation_jobs for polling authorization.

Revision ID: 0012_add_job_owner
Revises: 0011_add_password_reset_tokens
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_add_job_owner"
down_revision = "0011_add_password_reset_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "adaptation_jobs" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("adaptation_jobs")}
    if "owner_id" not in columns:
        op.add_column("adaptation_jobs", sa.Column("owner_id", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("adaptation_jobs", "owner_id")
