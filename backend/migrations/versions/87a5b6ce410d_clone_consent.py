"""Store account import acknowledgement."""
from alembic import op
import sqlalchemy as sa
revision = "87a5b6ce410d"
down_revision = "76f4a5bd309c"
branch_labels = None
depends_on = None
def upgrade():
    op.create_table("clone_import_consent",
        sa.Column("user_id",sa.String(36),sa.ForeignKey("app_user.id"),primary_key=True),
        sa.Column("version",sa.String(40),nullable=False),
        sa.Column("remember",sa.Boolean(),nullable=False),
        sa.Column("accepted_at",sa.DateTime(timezone=True),nullable=False))
def downgrade():
    op.drop_table("clone_import_consent")
