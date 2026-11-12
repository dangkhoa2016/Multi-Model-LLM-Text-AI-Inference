"""Add indexes used by CPU quota admission and operator maintenance.

Revision ID: 20261117_0002
Revises: 20261116_0001

Additive-only: no existing database rows are deleted.
"""
from __future__ import annotations

from alembic import op

revision = "20261117_0002"
down_revision = "20261116_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_runs_model_status", "runs", ["model_id", "status"])
    op.create_index("ix_usage_windows_bucket_start", "usage_windows", ["bucket_start"])


def downgrade() -> None:
    raise RuntimeError("Downgrade disabled: restore a reviewed database backup")
