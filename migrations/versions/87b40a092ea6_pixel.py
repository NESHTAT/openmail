"""Explicit per-mailbox reply preferences for Pixel."""

import sqlalchemy as sa
from alembic import op

revision = "87b40a092ea6"
down_revision = "71e8a12bc013"


def upgrade():
    op.add_column("accounts", sa.Column("pixel", sa.JSON()))
    op.add_column(
        "accounts", sa.Column("pixel_revision", sa.BigInteger(), nullable=False, server_default="0")
    )


def downgrade():
    op.drop_column("accounts", "pixel_revision")
    op.drop_column("accounts", "pixel")
