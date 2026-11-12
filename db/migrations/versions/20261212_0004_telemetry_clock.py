"""Record lifecycle clock provenance without backfilling existing rows."""
from alembic import op
import sqlalchemy as sa

revision = "20261212_0004"
down_revision = "20261128_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("runs", sa.Column("lifecycle_clock", sa.String(32), nullable=True))


def downgrade() -> None:
    raise RuntimeError("Downgrade disabled: restore a reviewed database backup")
