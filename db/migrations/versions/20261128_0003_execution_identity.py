"""Add durable execution identity without inferring historical routes."""
from alembic import op
import sqlalchemy as sa

revision = "20261128_0003"
down_revision = "20261117_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name, size in (("execution_mode", 32), ("worker_environment", 128),
                       ("worker_app", 128), ("worker_function", 128)):
        op.add_column("runs", sa.Column(name, sa.String(size), nullable=True))


def downgrade() -> None:
    raise RuntimeError("Downgrade disabled: restore a reviewed database backup")
