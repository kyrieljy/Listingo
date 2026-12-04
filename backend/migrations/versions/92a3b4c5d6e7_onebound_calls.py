from alembic import op
import sqlalchemy as sa

revision="92a3b4c5d6e7"
down_revision="8192a3b4c5d6"
branch_labels=None
depends_on=None

def upgrade():
    for name,kind,default in [('pricing_json',sa.Text(),'{}'),('daily_budget_mills',sa.Integer(),'0'),('concurrency',sa.Integer(),'1')]:
        op.add_column('onebound_account',sa.Column(name,kind,nullable=False,server_default=default))
    op.create_table('onebound_call',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('import_id',sa.String(36),nullable=False,index=True),sa.Column('account_id',sa.Integer(),nullable=False,index=True),
        sa.Column('site',sa.String(30),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('status',sa.String(32),nullable=False),sa.Column('estimated_mills',sa.Integer(),nullable=False),
        sa.Column('gallery_json',sa.Text()))

def downgrade():
    op.drop_table('onebound_call')
    for name in ('concurrency','daily_budget_mills','pricing_json'):op.drop_column('onebound_account',name)
