"""Encrypted OneBound test credentials."""
from alembic import op
import sqlalchemy as sa

revision = "8192a3b4c5d6"
down_revision = "708192a3b4c5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("onebound_account", sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("credentials", sa.Text, nullable=False))


def downgrade():
    op.drop_table("onebound_account")
