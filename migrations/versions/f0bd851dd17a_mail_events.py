"""Calendar events linked to source messages."""

import sqlalchemy as sa
from alembic import op

revision = "f0bd851dd17a"
down_revision = "ef76cc3f012d"


def upgrade():
    op.create_table(
        "events",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column(
            "message", sa.Text(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("day", sa.Text(), nullable=False),
        sa.Column("clock", sa.Text()),
        sa.Column("minutes", sa.BigInteger(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("revision", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_events_message", "events", ["message"])


def downgrade():
    op.drop_table("events")
