"""Optional EWS source and independent SMTP settings."""

import sqlalchemy as sa
from alembic import op

revision = "04c09f629aed"
down_revision = "83db1e521bac"

fields = ("protocol", "smtp_host", "smtp_login", "smtp_sender", "smtp_secret")


def upgrade():
    for field in fields:
        op.add_column("accounts", sa.Column(field, sa.Text()))
    op.add_column("accounts", sa.Column("smtp_port", sa.BigInteger()))
    op.add_column("messages", sa.Column("ews_id", sa.Text()))


def downgrade():
    op.drop_column("messages", "ews_id")
    for field in (*fields, "smtp_port"):
        op.drop_column("accounts", field)
