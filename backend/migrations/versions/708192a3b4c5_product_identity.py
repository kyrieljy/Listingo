"""Generic product identity, preserving legacy Amazon ASIN."""
from alembic import op
import sqlalchemy as sa
revision='708192a3b4c5'
down_revision='6f708192a3b4'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('clone_import',sa.Column('site',sa.String(30),nullable=True))
    op.add_column('clone_import',sa.Column('product_id',sa.String(128),nullable=True))
    op.create_index('ix_clone_import_site','clone_import',['site'])
    op.create_index('ix_clone_import_product_id','clone_import',['product_id'])
    from backend.app.services.parser_sites import site_for,product_id
    table=sa.table('clone_import',sa.column('id'),sa.column('source_url'),sa.column('platform'),sa.column('asin'),sa.column('site'),sa.column('product_id'))
    connection=op.get_bind()
    for row in connection.execute(sa.select(table.c.id,table.c.source_url,table.c.platform,table.c.asin)).mappings():
        try:site=site_for(row['source_url']);ident=product_id(row['source_url'])
        except ValueError:continue
        connection.execute(table.update().where(table.c.id==row['id']).values(site=site,product_id=row['asin'] or ident))

def downgrade():
    for name in ['product_id','site']:
        op.drop_index('ix_clone_import_'+name,table_name='clone_import')
        op.drop_column('clone_import',name)
