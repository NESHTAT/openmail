"""Mailbox authorization flow and provider binding."""

import sqlalchemy as sa
from alembic import op

revision = "2fd64199c770"
down_revision = "62be5ad1aa18"


def upgrade():
    op.add_column("accounts", sa.Column("oauth", sa.Text()))
    op.create_table(
        "oauth_requests",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column(
            "owner", sa.Text(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("expires", sa.BigInteger(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
    )
    op.create_index("ix_oauth_requests_owner", "oauth_requests", ["owner"])


def downgrade():
    op.drop_table("oauth_requests")
    op.drop_column("accounts", "oauth")
