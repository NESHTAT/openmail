"""Read each mailbox in stable chronological order without sorting message bodies."""

import sqlalchemy as sa
from alembic import op

revision = "91dc42c8089a"
down_revision = "87b40a092ea6"


def upgrade():
    op.create_index("ix_mail_order", "messages", ["account", sa.text("received DESC"), "id"])


def downgrade():
    op.drop_index("ix_mail_order", table_name="messages")
