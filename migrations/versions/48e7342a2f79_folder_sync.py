"""Opt-in IMAP folder synchronization."""

import sqlalchemy as sa
from alembic import op

revision = "48e7342a2f79"
down_revision = "2fd64199c770"


def upgrade():
    op.add_column("accounts", sa.Column("folders", sa.JSON()))


def downgrade():
    op.drop_column("accounts", "folders")
