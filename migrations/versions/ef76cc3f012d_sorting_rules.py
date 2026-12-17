"""Mailbox sorting rules, in priority order."""

import sqlalchemy as sa
from alembic import op

revision = "ef76cc3f012d"
down_revision = "ca487dc1341a"


def upgrade():
    op.add_column("accounts", sa.Column("rules", sa.JSON()))
    op.add_column(
        "accounts", sa.Column("rules_revision", sa.BigInteger(), nullable=False, server_default="0")
    )


def downgrade():
    op.drop_column("accounts", "rules_revision")
    op.drop_column("accounts", "rules")
