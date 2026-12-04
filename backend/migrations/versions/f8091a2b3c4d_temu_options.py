"""Advance the TEMU adapter to option-aware image selection."""
from alembic import op

revision = "f8091a2b3c4d"
down_revision = "e7f8091a2b3c"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        UPDATE parser_site_config
        SET adapter_version = replace(adapter_version, '-v2', '-v3')
        WHERE site IN ('temu_us', 'temu_uk', 'temu_de', 'temu_jp', 'temu_br')
          AND adapter_version LIKE 'everyinfra-temu-%-v2'
    """)


def downgrade():
    op.execute("""
        UPDATE parser_site_config
        SET adapter_version = replace(adapter_version, '-v3', '-v2')
        WHERE site IN ('temu_us', 'temu_uk', 'temu_de', 'temu_jp', 'temu_br')
          AND adapter_version LIKE 'everyinfra-temu-%-v3'
    """)
