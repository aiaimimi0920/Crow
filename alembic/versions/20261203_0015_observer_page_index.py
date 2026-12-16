"""An ordered, status-prefixed index for observer pages. No data backfill."""
from contextlib import nullcontext

from alembic import op
from sqlalchemy import text

revision = "20261203_0015"
down_revision = "20261104_0014"
branch_labels = None
depends_on = None
NAME = "ix_seed_item_observer_page"
TABLE = "fapai_seed_item"


def upgrade():
    ctx = op.get_context()
    pg = ctx.dialect.name == "postgresql"
    with ctx.autocommit_block() if pg else nullcontext():
        # Do not silently accept an invalid index left by an interrupted build.
        op.create_index(NAME, TABLE, ["status", text("last_seen_at DESC"), text("first_seen_at DESC"), "item_id"],
                        postgresql_concurrently=pg)


def downgrade():
    ctx = op.get_context()
    pg = ctx.dialect.name == "postgresql"
    with ctx.autocommit_block() if pg else nullcontext():
        op.drop_index(NAME, table_name=TABLE, postgresql_concurrently=pg)
