"""Record chat consent per private connection. Existing keys start without consent."""

import sqlalchemy as sa
from alembic import op

revision = "62be5ad1aa18"
down_revision = "91dcb23151a2"


def upgrade():
    op.add_column("models", sa.Column("chat_consent_at", sa.BigInteger()))


def downgrade():
    op.drop_column("models", "chat_consent_at")
