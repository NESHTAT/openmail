"""Keep the original subject separate from the editable draft."""

import sqlalchemy as sa
from alembic import op

revision = "da63bc8c5f24"
down_revision = "ce5ac4b705d2"


def upgrade():
    op.add_column("letters", sa.Column("recovered_subject", sa.Text()))


def downgrade():
    op.drop_column("letters", "recovered_subject")
