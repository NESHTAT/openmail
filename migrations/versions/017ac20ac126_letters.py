"""Standalone drafts."""

import sqlalchemy as sa
from alembic import op

revision = "017ac20ac126"
down_revision = "fdb8a35a204a"


def upgrade():
    op.create_table(
        "letters",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column(
            "account", sa.Text(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("files", sa.JSON(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
        sa.Column("updated", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_letters_account", "letters", ["account"])


def downgrade():
    op.drop_table("letters")
