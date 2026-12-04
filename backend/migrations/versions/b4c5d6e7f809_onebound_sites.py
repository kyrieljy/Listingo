from alembic import op
import sqlalchemy as sa

revision='b4c5d6e7f809'
down_revision='a3b4c5d6e7f8'
branch_labels=None
depends_on=None

def versions(reverse=False):
    table=sa.table('parser_site_config',sa.column('site'),sa.column('adapter_version'),sa.column('enabled'))
    sites=['temu_'+c for c in ('us','uk','de','jp','br')]+['taobao_cn','tmall_cn','1688_cn','pinduoduo_cn']
    for site in sites:
        name=site.replace('_','-')
        old=name+('-v2' if site=='temu_us' else '-v1')
        new='onebound-'+name+'-v1'
        op.execute(table.update().where(table.c.site==site,table.c.adapter_version==(new if reverse else old)).values(adapter_version=old if reverse else new,enabled=False))

def upgrade():
    op.add_column('onebound_account',sa.Column('balance_mills',sa.Integer(),nullable=True))
    op.add_column('onebound_account',sa.Column('warning_mills',sa.Integer(),nullable=False,server_default='0'))
    versions()

def downgrade():
    versions(True)
    op.drop_column('onebound_account','warning_mills')
    op.drop_column('onebound_account','balance_mills')
