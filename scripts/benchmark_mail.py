"""Reproducible SQLite experiment: uv run python -m scripts.benchmark_mail."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter

from cryptography.fernet import Fernet


def measure(state, size):
    key = Fernet.generate_key()
    (state / "openmail.key").write_bytes(key)
    os.environ.update(
        DATABASE_URL=f"sqlite:///{(state / 'mail.sqlite').as_posix()}",
        OPENMAIL_KEY=key.decode(),
        OPENMAIL_HOSTS="testserver",
        OPENMAIL_HTTPS="0",
        OTP_SMTP_HOST="",
        IMAP_HOSTS="",
        AI_BASE="",
    )
    from fastapi.testclient import TestClient

    from backend import backup
    from backend.db import accounts, engine, messages, schema, users
    from backend.main import app
    from backend.search import Filters, search

    schema.create_all(engine)
    stats = {"messages": size}
    with TestClient(app, headers={"X-OpenMail": "1"}) as client:
        client.post(
            "/api/auth",
            json=dict(action="register", email="bench@example.org", password="benchmark-only"),
        ).raise_for_status()
        with engine.begin() as db:
            owner = db.execute(users.select()).one()
            db.execute(accounts.insert().values(id="box", owner=owner.id, host="", login="demo"))
            for start in range(0, size, 500):
                db.execute(
                    messages.insert(),
                    [
                        dict(
                            id=f"{i:032x}",
                            account="box",
                            folder="INBOX",
                            epoch="1",
                            uid=i + 1,
                            sender=f"Автор {i % 100} <user{i % 100}@example.org>",
                            recipients="demo@example.org",
                            subject=f"Проект {i}",
                            thread=str(i),
                            received=1700000000 + i,
                            body="План работы на неделю. " * 12
                            + ("Сирень" if i % 1000 == 0 else ""),
                            files=[],
                            unread=i % 2,
                            analysis=dict(
                                summary="План работы",
                                category="Работа",
                                important=False,
                                reply=False,
                            ),
                            draft="Тест" if i == 0 else None,
                        )
                        for i in range(start, min(size, start + 500))
                    ],
                )
        with engine.connect() as db:
            start = perf_counter()
            hits = search(db, owner.id, "box", Filters(text="сирень"), 0, 0)
            stats["search_s"] = round(perf_counter() - start, 3)
            assert hits["total"] == (size + 999) // 1000
        start = perf_counter()
        result = client.get("/api/mail/box").raise_for_status()
        stats["mail_s"] = round(perf_counter() - start, 3)
        stats["response_mib"] = round(len(result.content) / 2**20, 1)
        assert result.content.count(b'"account":"box"') == size
        if sys.platform in ("darwin", "linux"):
            import resource

            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            stats["peak_mib"] = round(peak / (2**20 if sys.platform == "darwin" else 1024), 1)
        del result
        start = perf_counter()
        compact = client.get(
            "/api/mail/box", headers={"Accept": "application/x-ndjson"}
        ).raise_for_status()
        stats["compact_s"] = round(perf_counter() - start, 3)
        stats["compact_mib"] = round(len(compact.content) / 2**20, 1)
        assert compact.content.endswith(b"null\n")
        assert (
            compact.content.count(b'"account":"box"') == size and b'"body":' not in compact.content
        )
        headers = {
            "Accept": "application/x-ndjson",
            "X-Mail-Cursor": compact.headers["X-Mail-Cursor"],
        }
        del compact
        start = perf_counter()
        assert client.get("/api/mail/box", headers=headers).status_code == 204
        stats["idle_ms"] = round((perf_counter() - start) * 1000, 2)
        with engine.begin() as db:
            db.execute(messages.update().where(messages.c.id == "0" * 32).values(unread=1))
        start = perf_counter()
        delta = client.get("/api/mail/box", headers=headers).raise_for_status()
        stats["delta_ms"] = round((perf_counter() - start) * 1000, 2)
        stats["delta_bytes"] = len(delta.content)
        assert delta.content.count(b'"account":"box"') == 1
    engine.dispose()
    start = perf_counter()
    name = backup.snapshot(state, owner.id, owner.password, key)
    stats["backup_s"] = round(perf_counter() - start, 3)
    fresh = state / "fresh"
    fresh.mkdir()
    shutil.copyfile(state / "openmail.key", fresh / "openmail.key")
    (state / "backups" / name).rename(fresh / "restore.openmail")
    start = perf_counter()
    backup.restore(fresh)
    stats["restore_s"] = round(perf_counter() - start, 3)
    with closing(sqlite3.connect(fresh / "mail.sqlite")) as db:
        assert db.execute("SELECT count(*),max(draft) FROM messages").fetchone() == (size, "Тест")
    print(json.dumps(stats), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, choices=[10000, 50000, 100000])
    args = parser.parse_args()
    if args.size:
        with tempfile.TemporaryDirectory() as temp:
            measure(Path(temp), args.size)
    else:
        for size in (10000, 50000, 100000):
            subprocess.run(
                [sys.executable, "-m", "scripts.benchmark_mail", "--size", str(size)], check=True
            )
