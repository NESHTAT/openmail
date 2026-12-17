"""Private model connections and per-account selection."""

import sqlalchemy as sa
from alembic import op

revision = "91dcb23151a2"
down_revision = "df76ae9ed385"


def upgrade():
    op.add_column("users", sa.Column("active_model", sa.Text()))
    op.create_table(
        "models",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column(
            "owner", sa.Text(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("secret", sa.Text(), nullable=False),
        sa.UniqueConstraint("owner", "provider", "model"),
    )
    op.create_index("ix_models_owner", "models", ["owner"])


def downgrade():
    op.drop_table("models")
    op.drop_column("users", "active_model")
