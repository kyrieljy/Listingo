"""Persist the supplier concurrency reservation timestamp across retries."""
from alembic import op
import sqlalchemy as sa

revision = "d6e7f8091a2b"
down_revision = "c5d6e7f8091a"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("onebound_call", sa.Column("reserved_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE onebound_call SET reserved_at = created_at WHERE reserved_at IS NULL")
    op.alter_column("onebound_call", "reserved_at", nullable=False, server_default=sa.func.now())


def downgrade():
    op.drop_column("onebound_call", "reserved_at")
