"""Mailbox-specific project filters."""

import sqlalchemy as sa
from alembic import op

revision = "ca487dc1341a"
down_revision = "b3058aff318d"


def upgrade():
    op.create_table(
        "projects",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column(
            "account", sa.Text(), sa.ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("terms", sa.JSON(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_projects_account", "projects", ["account"])


def downgrade():
    op.drop_table("projects")
