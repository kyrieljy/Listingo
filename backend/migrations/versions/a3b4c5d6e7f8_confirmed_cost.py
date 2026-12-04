from alembic import op
import sqlalchemy as sa
revision="a3b4c5d6e7f8"
down_revision="92a3b4c5d6e7"
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('onebound_call',sa.Column('confirmed_mills',sa.Integer(),nullable=True))

def downgrade():
    op.drop_column('onebound_call','confirmed_mills')
