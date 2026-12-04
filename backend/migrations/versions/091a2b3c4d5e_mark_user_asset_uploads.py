"""Keep parsed reference images out of the user's uploaded-image history."""

import sqlalchemy as sa
from alembic import op

revision = "091a2b3c4d5e"
down_revision = "f8091a2b3c4d"
branch_labels = None
depends_on = None


def upgrade():
    # Bound how long a migration can queue existing asset traffic behind its table lock.
    op.execute("SET LOCAL lock_timeout = '2s'")
    op.add_column("asset", sa.Column("is_user_upload", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("""
        WITH parsed_assets AS (
            SELECT DISTINCT image_id
            FROM clone_import
            CROSS JOIN LATERAL jsonb_array_elements_text(CAST(asset_ids_json AS jsonb)) AS images(image_id)
        )
        UPDATE asset
        SET is_user_upload = TRUE
        WHERE user_id IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM parsed_assets WHERE image_id = asset.id)
          AND original_name !~ '^(amazon|temu|taobao|tmall|1688|pinduoduo|jd|aliexpress|xianyu|dewu|ebay|etsy|olx|shopee|walmart|google_shopping|craigslist)-(gallery|detail)$'
    """)


def downgrade():
    op.drop_column("asset", "is_user_upload")
