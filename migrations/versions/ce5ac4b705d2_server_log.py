"""Commit-ordered per-mailbox deltas for PostgreSQL."""

import sqlalchemy as sa
from alembic import op

revision = "ce5ac4b705d2"
down_revision = "ab86c524ce17"

events = {
    "messages": "INSERT OR UPDATE OR DELETE",
    "memory": "INSERT OR UPDATE OR DELETE",
    "projects": "INSERT OR UPDATE OR DELETE",
    "accounts": "UPDATE OF rules",
}


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    for name in ("mail_clock", "mail_log"):
        journal = name == "mail_log"
        op.create_table(
            name,
            sa.Column(
                "account",
                sa.Text,
                sa.ForeignKey("accounts.id", ondelete="CASCADE"),
                primary_key=True,
            ),
            sa.Column("seq", sa.BigInteger, nullable=False, primary_key=journal),
            *([sa.Column("mid", sa.Text), sa.Column("thread", sa.Text)] if journal else []),
        )
    # A sequence alone could publish N+1 while the transaction writing N is
    # still in flight. The clock row stays locked until commit or rollback.
    op.execute("""
        CREATE FUNCTION openmail_record_change() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            box_id text;
            message_id text;
            thread_key text;
            tick bigint;
        BEGIN
            IF TG_TABLE_NAME = 'messages' THEN
                IF TG_OP = 'DELETE' THEN
                    box_id := OLD.account;
                    message_id := OLD.id;
                    thread_key := OLD.thread;
                ELSE
                    box_id := NEW.account;
                    message_id := NEW.id;
                    thread_key := NEW.thread;
                    IF TG_OP = 'UPDATE' AND NEW.thread IS DISTINCT FROM OLD.thread THEN
                        message_id := NULL;
                    END IF;
                END IF;
            ELSIF TG_TABLE_NAME = 'memory' THEN
                message_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.message ELSE NEW.message END;
                SELECT account, thread INTO box_id, thread_key FROM messages WHERE id=message_id;
            ELSIF TG_TABLE_NAME = 'projects' THEN
                box_id := CASE WHEN TG_OP = 'DELETE' THEN OLD.account ELSE NEW.account END;
            ELSE
                box_id := NEW.id;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM accounts WHERE id=box_id) THEN
                RETURN NULL;
            END IF;
            INSERT INTO mail_clock(account,seq) VALUES (box_id,1)
            ON CONFLICT (account) DO UPDATE SET seq=mail_clock.seq+1
            RETURNING seq INTO tick;
            INSERT INTO mail_log(account,seq,mid,thread)
                VALUES (box_id,tick,message_id,thread_key);
            DELETE FROM mail_log WHERE account=box_id AND seq <= tick-256;
            RETURN NULL;
        END;
        $$""")
    for table, event in events.items():
        op.execute(f"""CREATE TRIGGER mail_log_{table} AFTER {event} ON {table}
                    FOR EACH ROW EXECUTE FUNCTION openmail_record_change()""")


def downgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in events:
        op.execute(f"DROP TRIGGER mail_log_{table} ON {table}")
    op.execute("DROP FUNCTION openmail_record_change()")
    op.drop_table("mail_log")
    op.drop_table("mail_clock")
