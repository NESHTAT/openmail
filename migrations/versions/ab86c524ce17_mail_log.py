"""Mailbox delta cursor for desktop profiles."""

from alembic import op

from backend.db import schema
from backend.mail_log import register_log, triggers

revision = "ab86c524ce17"
down_revision = "91dc42c8089a"


def upgrade():
    op.create_index("ix_mail_thread", "messages", ["account", "thread"])
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        schema.tables["mail_log"].create(conn)
        register_log(schema, conn)


def downgrade():
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        for name, _ in triggers():
            conn.exec_driver_sql(f"DROP TRIGGER {name}")
        op.drop_table("mail_log")
    op.drop_index("ix_mail_thread", table_name="messages")
