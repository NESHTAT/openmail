"""Persist confirmed outgoing schedules separately from active SMTP attempts."""

import sqlalchemy as sa
from alembic import op

revision = "71e8a12bc013"
down_revision = "57abc1f42e04"


def upgrade():
    op.add_column("letters", sa.Column("scheduled_at", sa.BigInteger()))
    op.add_column("letters", sa.Column("scheduled_route", sa.Text()))
    op.create_index("ix_letters_scheduled_at", "letters", ["scheduled_at"])


def downgrade():
    op.drop_index("ix_letters_scheduled_at", table_name="letters")
    op.drop_column("letters", "scheduled_route")
    op.drop_column("letters", "scheduled_at")
