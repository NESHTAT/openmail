"""Mailbox organization independent of provider flags and folder identities."""

import sqlalchemy as sa
from alembic import op

revision = "57abc1f42e04"
down_revision = "04c09f629aed"


def upgrade():
    op.add_column("accounts", sa.Column("local_folders", sa.JSON()))
    op.add_column("messages", sa.Column("local_unread", sa.BigInteger()))
    op.add_column("messages", sa.Column("local_folder", sa.Text()))
    op.add_column(
        "messages", sa.Column("local_revision", sa.BigInteger(), nullable=False, server_default="0")
    )


def downgrade():
    for key in ("local_revision", "local_folder", "local_unread"):
        op.drop_column("messages", key)
    op.drop_column("accounts", "local_folders")
