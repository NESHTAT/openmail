"""Verify commit ordering and pruning in the disposable PostgreSQL CI stack."""

import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sqlalchemy import func, select

from backend.db import accounts, engine, mail_clock, mail_log, messages, users
from backend.main import mail_changes


def main():
    assert engine.dialect.name == "postgresql"
    owner, box, first, second = [secrets.token_hex(16) for _ in range(4)]
    ready = Barrier(2, timeout=15)

    def write(mid):
        with engine.begin() as conn:
            conn.exec_driver_sql("SET LOCAL statement_timeout = '15s'")
            ready.wait()
            conn.execute(messages.insert().values(id=mid, account=box, thread=mid))

    with engine.begin() as conn:
        conn.execute(
            users.insert().values(id=owner, email=owner + "@example.org", password="disabled")
        )
        conn.execute(accounts.insert().values(id=box, owner=owner, host="", login="fixture"))
    try:
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(write, [first, second]))
        with engine.connect() as conn:
            headers, changes = mail_changes(conn, box, "0")
            assert headers["X-Mail-Cursor"] == "2"
            assert changes == (sorted([first, second]), sorted([first, second]))
            conn.execute(messages.delete().where(messages.c.id == first))
            conn.rollback()
            assert mail_changes(conn, box, "2")[1] == ([], [])
        with engine.begin() as conn:
            conn.execute(messages.delete().where(messages.c.id == first))
            assert mail_changes(conn, box, "2")[1] == ([first], [first])
            conn.execute(accounts.update().where(accounts.c.id == box).values(rules=[]))
            assert mail_changes(conn, box, "3")[1] is None
            conn.execute(
                messages.insert(), [dict(id=secrets.token_hex(16), account=box) for _ in range(257)]
            )
            assert mail_changes(conn, box, "4")[1] is None
            assert (
                conn.scalar(
                    select(func.count()).select_from(mail_log).where(mail_log.c.account == box)
                )
                == 256
            )
    finally:
        with engine.begin() as conn:
            conn.execute(users.delete().where(users.c.id == owner))
    with engine.connect() as conn:
        for table in (mail_clock, mail_log):
            assert conn.scalar(select(table.c.seq).where(table.c.account == box)) is None
    print("PostgreSQL: concurrent writes, rollback, deletion, invalidation and pruning OK")


if __name__ == "__main__":
    main()
