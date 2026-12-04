"""Store supplier task identifiers without rewriting historical billing."""
from alembic import op
import sqlalchemy as sa

revision = "c5d6e7f8091a"
down_revision = "b4c5d6e7f809"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("onebound_account", sa.Column("requests_per_minute", sa.Integer(), nullable=False, server_default="60"))
    op.add_column("onebound_call", sa.Column("remote_job_id", sa.String(128)))
    op.add_column("onebound_call", sa.Column("remote_request_id", sa.String(128)))
    table=sa.table("parser_site_config",sa.column("adapter_version"),sa.column("enabled"))
    op.execute(table.update().where(table.c.adapter_version.like("onebound-%")).values(
        adapter_version=sa.func.replace(table.c.adapter_version,"onebound-","everyinfra-"),enabled=False))


def downgrade():
    table=sa.table("parser_site_config",sa.column("adapter_version"),sa.column("enabled"))
    op.execute(table.update().where(table.c.adapter_version.like("everyinfra-%")).values(
        adapter_version=sa.func.replace(table.c.adapter_version,"everyinfra-","onebound-"),enabled=False))
    op.drop_column("onebound_call","remote_request_id")
    op.drop_column("onebound_call","remote_job_id")
    op.drop_column("onebound_account","requests_per_minute")
