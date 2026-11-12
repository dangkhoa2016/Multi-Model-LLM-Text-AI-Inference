"""Initial persistent LLM/Text CPU schema.

Revision ID: 20261116_0001
Revises:
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261116_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("client_quotas",
                    sa.Column("client_id", sa.String(64), primary_key=True),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                              server_default=sa.text("CURRENT_TIMESTAMP")))
    op.create_table("model_quotas",
                    sa.Column("model_id", sa.String(64), primary_key=True),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                              server_default=sa.text("CURRENT_TIMESTAMP")))
    op.create_table("jobs",
                    sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("client_id", sa.String(64), nullable=False),
                    sa.Column("request_id", sa.String(36), nullable=False),
                    sa.Column("idempotency_key", sa.String(128)),
                    sa.Column("fingerprint", sa.String(64), nullable=False),
                    sa.Column("kind", sa.String(24), nullable=False),
                    sa.Column("purpose", sa.String(32), nullable=False),
                    sa.Column("model_requested", sa.String(256), nullable=False),
                    sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
                    sa.Column("prompt_sha256", sa.String(64), nullable=False),
                    sa.Column("config_sha256", sa.String(64), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                              server_default=sa.text("CURRENT_TIMESTAMP")),
                    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                              server_default=sa.text("CURRENT_TIMESTAMP")),
                    sa.UniqueConstraint("client_id", "request_id", name="uq_jobs_client_request"),
                    sa.UniqueConstraint("client_id", "idempotency_key", name="uq_jobs_client_idempotency"))
    op.create_index("ix_jobs_client_created", "jobs", ["client_id", "created_at"])
    op.create_table("runs",
                    sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id", ondelete="CASCADE"),
                              nullable=False),
                    sa.Column("model_id", sa.String(64), nullable=False),
                    sa.Column("model_revision", sa.String(128)),
                    sa.Column("quantization", sa.String(32), nullable=False),
                    sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
                    sa.Column("claim_token", sa.String(36)),
                    sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="1"),
                    sa.Column("result_json", sa.Text()),
                    sa.Column("metrics_json", sa.Text()),
                    sa.Column("config_json", sa.Text()),
                    sa.Column("error_code", sa.String(64)),
                    sa.Column("modal_call_id", sa.String(128)),
                    sa.Column("dispatch_claimed_at", sa.DateTime(timezone=True)),
                    sa.Column("started_at", sa.DateTime(timezone=True)),
                    sa.Column("finished_at", sa.DateTime(timezone=True)),
                    sa.UniqueConstraint("job_id", "model_id", "attempt_count", name="uq_run_model_attempt"))
    op.create_index("ix_runs_job_id", "runs", ["job_id"])
    op.create_table("usage_windows",
                    sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
                    sa.Column("client_id", sa.String(64), nullable=False),
                    sa.Column("scope", sa.String(64), nullable=False),
                    sa.Column("bucket_start", sa.Integer(), nullable=False),
                    sa.Column("used", sa.Integer(), nullable=False),
                    sa.UniqueConstraint("client_id", "scope", "bucket_start", name="uq_usage_window"))


def downgrade() -> None:
    # Refuse destructive schema downgrade; restore a verified backup instead.
    raise RuntimeError("Downgrade disabled: restore a reviewed database backup")
