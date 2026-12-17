import json
import os
import secrets
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from .auth import now
from .connector import AuthorizationExpired, FolderUnavailable
from .db import accounts as a
from .db import engine, memory
from .db import messages as m
from .intelligence import analyze
from .mail_oauth import mailbox


def record(account, epoch, uid, unread, item, folder="INBOX"):
    analysis = analyze(item["subject"], item["body"])
    if folder != "INBOX":
        analysis.update(reply=False, task="", requests=[])
    return dict(
        id=secrets.token_hex(16),
        account=account,
        folder=folder,
        epoch=epoch,
        uid=uid,
        unread=int(unread),
        analysis=analysis,
        task="предложено" if analysis["task"] else None,
        **item,
    )


def tick():
    lease = secrets.token_hex()
    with engine.begin() as c:
        row = c.execute(
            select(a)
            .where(a.c.host != "", a.c.due <= now())
            .order_by(a.c.due)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if not row:
            return False
        c.execute(
            a.update()
            .where(a.c.id == row.id)
            .values(lease=lease, due=now() + 180, state="Синхронизация")
        )
    guard = (a.c.id == row.id) & (a.c.owner == row.owner) & (a.c.lease == lease)
    try:
        client = mailbox(row)
        deadline = time.monotonic() + 120
        folders = dict(row.folders or {})
        pending = False
        added = 0
        for folder in ["INBOX", *folders]:
            if folders.get(folder) == "off":
                continue
            if time.monotonic() >= deadline:
                pending = True
                break
            with engine.connect() as c:
                known = {
                    (r.epoch, r.uid): r
                    for r in c.execute(
                        select(m.c.id, m.c.uid, m.c.epoch, m.c.unread).where(
                            m.c.account == row.id, m.c.folder == folder
                        )
                    )
                }
            try:
                snapshot = client.snapshot(row.days, set(known), folder, deadline)
            except AuthorizationExpired:
                raise
            except Exception as exc:
                if folder == "INBOX":
                    raise
                folders[folder] = "missing" if isinstance(exc, FolderUnavailable) else "error"
                continue
            with engine.begin() as c:
                if not c.scalar(select(a.c.id).where(guard).with_for_update()):
                    return True
                pending |= reconcile(c, row.id, folder, known, *snapshot)
            added += len(snapshot[2])
            if folder != "INBOX":
                folders[folder] = "ready"
        with engine.begin() as c:
            c.execute(
                a.update()
                .where(guard)
                .values(
                    folders=folders,
                    state="Загрузка" if pending else "Готово",
                    due=now() + (3 if pending else 900),
                    last_sync=now(),
                    errors=0,
                    lease=None,
                )
            )
        print(json.dumps({"event": "sync", "added": added}), flush=True)
    except Exception as exc:
        expired = isinstance(exc, AuthorizationExpired)
        print(json.dumps({"event": "sync_error", "type": type(exc).__name__}), flush=True)
        with engine.begin() as c:
            c.execute(
                a.update()
                .where(guard)
                .values(
                    state=("Повторите вход" if row.oauth else "Обновите пароль IMAP")
                    if expired
                    else "Ошибка подключения или чтения",
                    lease=None,
                    errors=row.errors + 1,
                    due=None
                    if expired
                    else now() + min(3600, 30 * 2 ** min(7, row.errors)) + secrets.randbelow(10),
                )
            )
    return True


def reconcile(c, account, folder, known, epoch, flags, fresh, retained):
    for (old, uid), r in known.items():
        if old == epoch and uid in retained:
            # Check edits at deletion time, not before the IMAP round trip.
            c.execute(
                m.delete().where(
                    m.c.id == r.id,
                    (m.c.draft.is_(None)) | (m.c.draft == ""),
                    (m.c.task.is_(None)) | (m.c.task == "предложено"),
                    m.c.category.is_(None),
                    ~select(memory.c.id).where(memory.c.message == r.id).exists(),
                )
            )
        elif old != epoch or uid not in flags:
            c.execute(m.delete().where(m.c.id == r.id))
        elif r.unread != flags[uid]:
            c.execute(m.update().where(m.c.id == r.id).values(unread=int(flags[uid])))
    for uid, item in fresh.items():
        c.execute(m.insert().values(**record(account, epoch, uid, flags[uid], item, folder)))
    return any((epoch, i) not in known and i not in fresh for i in flags)


def run(heartbeat=False):
    while True:
        try:
            worked = tick()
            if heartbeat:
                path = Path(os.environ["OPENMAIL_HEARTBEAT"])
                fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
                try:
                    os.utime(fd)
                finally:
                    os.close(fd)
            if not worked:
                time.sleep(3)
        except OperationalError:
            print('{"event":"database_unavailable"}', flush=True)
            time.sleep(5)


if __name__ == "__main__":
    run(heartbeat=bool(os.getenv("OPENMAIL_HEARTBEAT")))
