"""Track new unread deliveries independently of the unread count."""

import sqlalchemy as sa
from alembic import op

revision = "b3058aff318d"
down_revision = "91dc2b805f31"


def upgrade():
    op.add_column("accounts", sa.Column("inbox_cursor", sa.JSON()))


def downgrade():
    op.drop_column("accounts", "inbox_cursor")
