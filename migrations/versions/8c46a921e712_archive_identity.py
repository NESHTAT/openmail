"""Fingerprint complete messages for local archive continuity."""

import sqlalchemy as sa
from alembic import op

revision = "8c46a921e712"
down_revision = "48e7342a2f79"


def upgrade():
    op.add_column("messages", sa.Column("mime_sha256", sa.Text()))


def downgrade():
    op.drop_column("messages", "mime_sha256")
