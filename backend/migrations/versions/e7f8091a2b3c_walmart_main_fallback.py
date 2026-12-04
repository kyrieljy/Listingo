"""Distinguish Walmart gallery and main-image requests without rewriting charges."""
from alembic import op
import sqlalchemy as sa

revision = "e7f8091a2b3c"
down_revision = "d6e7f8091a2b"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("onebound_call", sa.Column("provider_action", sa.String(40)))
    op.execute("""
        UPDATE onebound_call AS call
        SET provider_action = CASE WHEN task.adapter_version = 'everyinfra-walmart-us-v1'
                                   THEN 'product_detail' ELSE 'profile' END
        FROM clone_import AS task
        WHERE call.import_id = task.id AND task.site = 'walmart_us' AND call.account_id = 3
    """)
    op.execute("""
        UPDATE onebound_call AS call
        SET gallery_json = '{"error_code":"EVERYINFRA_NO_GALLERY"}'
        FROM clone_import AS task
        WHERE call.import_id = task.id AND call.account_id = 3 AND call.provider_action = 'profile'
          AND task.error_code = 'EVERYINFRA_NO_GALLERY' AND call.status = 'confirmed'
          AND call.gallery_json IS NULL
    """)
    op.execute("""
        UPDATE parser_site_config SET enabled = false
        WHERE site IN ('dewu_cn', 'xianyu_cn')
    """)
    op.execute("""
        UPDATE parser_site_config
        SET adapter_version = 'everyinfra-walmart-us-v3'
        WHERE site = 'walmart_us' AND adapter_version = 'everyinfra-walmart-us-v2'
    """)
    op.execute("""
        UPDATE parser_site_config
        SET adapter_version = replace(adapter_version, '-v1', '-v2')
        WHERE site IN ('temu_us', 'temu_uk', 'temu_de', 'temu_jp', 'temu_br')
          AND adapter_version LIKE 'everyinfra-temu-%-v1'
    """)


def downgrade():
    op.execute("""
        UPDATE onebound_call SET gallery_json = NULL
        WHERE account_id = 3 AND provider_action = 'profile'
          AND gallery_json = '{"error_code":"EVERYINFRA_NO_GALLERY"}'
    """)
    op.execute("""
        UPDATE parser_site_config SET adapter_version = 'everyinfra-walmart-us-v2'
        WHERE site = 'walmart_us' AND adapter_version = 'everyinfra-walmart-us-v3'
    """)
    op.execute("""
        UPDATE parser_site_config
        SET adapter_version = replace(adapter_version, '-v2', '-v1')
        WHERE site IN ('temu_us', 'temu_uk', 'temu_de', 'temu_jp', 'temu_br')
          AND adapter_version LIKE 'everyinfra-temu-%-v2'
    """)
    op.drop_column("onebound_call", "provider_action")
