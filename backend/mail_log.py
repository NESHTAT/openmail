"""Bounded mailbox change log."""

import sqlalchemy as sa


def create_log(metadata, seq_type=sa.Integer):
    return sa.Table(
        "mail_log",
        metadata,
        sa.Column(
            "account", sa.Text, sa.ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("seq", seq_type, primary_key=True),
        sa.Column("mid", sa.Text),
        sa.Column("thread", sa.Text),
    )


def triggers():
    for table in ("messages", "memory", "projects", "accounts"):
        for action in ("insert", "update", "delete"):
            ref = "OLD" if action == "delete" else "NEW"
            box, mid, thread = f"{ref}.account", "NULL", "NULL"
            if table == "accounts":
                if action != "update":
                    continue
                action = "update of rules"
                box = "NEW.id"
            elif table == "messages":
                mid, thread = f"{ref}.id", f"{ref}.thread"
                if action == "update":
                    # A changed thread key invalidates both conversations.
                    mid = "CASE WHEN OLD.thread IS NEW.thread THEN NEW.id END"
            elif table == "memory":
                mid = f"{ref}.message"
                box = f"(SELECT account FROM messages WHERE id={mid})"
                thread = f"(SELECT thread FROM messages WHERE id={mid})"
            name = f"mail_log_{table}_{action.split()[0]}"
            yield (
                name,
                f"""CREATE TRIGGER IF NOT EXISTS {name} AFTER {action} ON {table}
                WHEN EXISTS (SELECT 1 FROM accounts WHERE id={box})
                BEGIN
                  INSERT INTO mail_log(account,seq,mid,thread)
                  VALUES ({box},(SELECT coalesce(max(seq),0)+1 FROM mail_log WHERE account={box}),
                          {mid},{thread});
                  DELETE FROM mail_log WHERE account={box} AND seq <=
                      (SELECT max(seq)-256 FROM mail_log WHERE account={box});
                END""",
            )


def register_log(metadata, conn, **kw):
    for _, sql in triggers():
        conn.exec_driver_sql(sql)
