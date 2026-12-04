"""Use a new 1688 adapter version for SKU gallery results."""

from alembic import op

revision = "76f4a5bd309c"
down_revision = "091a2b3c4d5e"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE parser_site_config SET adapter_version = 'everyinfra-1688-cn-v2' "
               "WHERE site = '1688_cn' AND adapter_version = 'everyinfra-1688-cn-v1'")


def downgrade():
    op.execute("UPDATE parser_site_config SET adapter_version = 'everyinfra-1688-cn-v1' "
               "WHERE site = '1688_cn' AND adapter_version = 'everyinfra-1688-cn-v2'")
