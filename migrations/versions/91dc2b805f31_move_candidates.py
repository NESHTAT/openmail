"""Remember potential moves between bounded IMAP batches."""

import sqlalchemy as sa
from alembic import op

revision = "91dc2b805f31"
down_revision = "8c46a921e712"


def upgrade():
    op.add_column("accounts", sa.Column("move_candidates", sa.JSON()))


def downgrade():
    op.drop_column("accounts", "move_candidates")
