"""Versioned parser diagnostics and site controls."""
from alembic import op
import sqlalchemy as sa

revision='6f708192a3b4'
down_revision='5e6f708192a3'
branch_labels=None
depends_on=None


def upgrade():
    for column in [sa.Column('origin',sa.String(20),nullable=False,server_default='legacy'),sa.Column('entry',sa.String(20),nullable=False,server_default='single'),sa.Column('asin',sa.String(10)),sa.Column('adapter_version',sa.String(60),nullable=False,server_default='legacy'),sa.Column('started_at',sa.DateTime(timezone=True)),sa.Column('completed_at',sa.DateTime(timezone=True)),sa.Column('metadata_json',sa.Text(),nullable=False,server_default='{}')]:
        op.add_column('clone_import',column)
    op.add_column('clone_import',sa.Column('selected_count',sa.Integer(),nullable=False,server_default='0'))
    op.add_column('clone_import',sa.Column('selected_at',sa.DateTime(timezone=True)))
    for name in ['origin','asin']:op.create_index('ix_clone_import_'+name,'clone_import',[name])
    op.create_table('parser_site_config',sa.Column('site',sa.String(30),primary_key=True),sa.Column('enabled',sa.Boolean(),nullable=False),sa.Column('adapter_version',sa.String(60),nullable=False),sa.Column('concurrency',sa.Integer(),nullable=False),sa.Column('timeout_seconds',sa.Integer(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))
    op.create_table('parser_attempt',sa.Column('id',sa.String(36),primary_key=True),sa.Column('import_id',sa.String(36),sa.ForeignKey('clone_import.id'),nullable=False),sa.Column('number',sa.Integer(),nullable=False),sa.Column('adapter_version',sa.String(60),nullable=False),sa.Column('status',sa.String(30),nullable=False),sa.Column('image_count',sa.Integer(),nullable=False),sa.Column('error_code',sa.String(40)),sa.Column('duration_ms',sa.Float(),nullable=False),sa.Column('queue_ms',sa.Float(),nullable=False),sa.Column('stages_json',sa.Text(),nullable=False),sa.Column('result_json',sa.Text(),nullable=False),sa.Column('completed_at',sa.DateTime(timezone=True)),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),sa.UniqueConstraint('import_id','number',name='uq_parser_attempt_number'))
    op.create_table('parser_quality_report',sa.Column('id',sa.String(36),primary_key=True),sa.Column('site',sa.String(30),nullable=False),sa.Column('adapter_version',sa.String(60),nullable=False),sa.Column('reviewed_by',sa.String(36),sa.ForeignKey('app_user.id'),nullable=False),sa.Column('passed',sa.Boolean(),nullable=False),sa.Column('report_json',sa.Text(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('ix_parser_quality_report_site','parser_quality_report',['site'])
    op.create_index('ix_parser_quality_report_adapter_version','parser_quality_report',['adapter_version'])
    op.create_index('ix_parser_attempt_import_id','parser_attempt',['import_id'])


def downgrade():
    op.drop_table('parser_quality_report')
    op.drop_table('parser_attempt');op.drop_table('parser_site_config')
    for name in ['origin','asin']:op.drop_index('ix_clone_import_'+name,table_name='clone_import')
    for name in ['origin','entry','asin','adapter_version','started_at','completed_at','metadata_json','selected_count','selected_at']:op.drop_column('clone_import',name)
