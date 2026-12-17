"""Mailbox reply library and signature."""

import sqlalchemy as sa
from alembic import op

revision = "fdb8a35a204a"
down_revision = "f0bd851dd17a"


def upgrade():
    op.add_column("accounts", sa.Column("replies", sa.JSON()))
    op.add_column(
        "accounts",
        sa.Column("replies_revision", sa.BigInteger(), nullable=False, server_default="0"),
    )


def downgrade():
    op.drop_column("accounts", "replies_revision")
    op.drop_column("accounts", "replies")
