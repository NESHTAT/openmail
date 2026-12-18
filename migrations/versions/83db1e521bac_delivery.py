"""Persist submission state alongside the exact draft revision."""

import sqlalchemy as sa
from alembic import op

revision = "83db1e521bac"
down_revision = "017ac20ac126"


def upgrade():
    op.add_column("letters", sa.Column("delivery", sa.Text()))


def downgrade():
    op.drop_column("letters", "delivery")
