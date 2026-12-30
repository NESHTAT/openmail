import json
import os
import secrets
import threading
import time
from collections import Counter
from html import escape
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from .auth import now
from .connector import AuthorizationExpired, FolderUnavailable
from .db import accounts as a
from .db import engine, events, letters, memory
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


def inbox_cursor(previous, scan, pending):
    """Emit one event per completed sync, never for initial import or UID reset."""
    known, epoch, flags, fresh, _ = scan
    cursor = dict(previous or {})
    if cursor.get("epoch") != epoch:
        cursor = dict(epoch=epoch, sequence=cursor.get("sequence", 0), high=0, importing=True)
    if not cursor.get("importing") and any(
        uid > cursor["high"] and flags[uid] and (epoch, uid) not in known for uid in fresh
    ):
        cursor["notify"] = True
    if not pending:
        cursor.pop("importing", None)
        cursor["high"] = max(cursor["high"], max(flags, default=0))
        if cursor.pop("notify", False):
            cursor["sequence"] += 1
    return cursor


def claim(lease):
    with engine.begin() as c:
        if c.dialect.name == "sqlite":
            # FOR UPDATE is ignored by SQLite. Serialize only the short claim,
            # never the remote connection or the download.
            c.exec_driver_sql("BEGIN IMMEDIATE")
        row = c.execute(
            select(a)
            .where(a.c.host != "", a.c.due <= now())
            .order_by(a.c.due)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if not row:
            return None
        c.execute(
            a.update()
            .where(a.c.id == row.id)
            .values(lease=lease, due=now() + 180, state="Синхронизация")
        )
        return row


def tick():
    lease = secrets.token_hex()
    row = claim(lease)
    if not row:
        return False
    guard = (a.c.id == row.id) & (a.c.owner == row.owner) & (a.c.lease == lease)
    try:
        client = mailbox(row)
        deadline = time.monotonic() + 120
        folders = dict(row.folders or {})
        pending = False
        added = 0
        scans = {}
        archive_enabled = folders.get("ARCHIVE") not in (None, "off")
        candidates = dict(row.move_candidates or {}) if archive_enabled else {}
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
                        select(
                            m.c.id, m.c.uid, m.c.epoch, m.c.unread, m.c.mime_sha256, m.c.ews_id
                        ).where(m.c.account == row.id, m.c.folder == folder)
                    )
                }
            try:
                # Upgrade old rows in bounded batches only when archive sync is enabled.
                recheck = {
                    key
                    for key, r in known.items()
                    if r.mime_sha256 is None and folder in ("INBOX", "ARCHIVE") and archive_enabled
                }
                staged = {(e, uid) for e, uid, _ in candidates.get(folder, [])}
                if row.protocol == "ews":
                    snapshot = client.scan(
                        row.days, known, folder, deadline, (row.inbox_cursor or {}).get("high", 0)
                    )
                else:
                    snapshot = client.snapshot(
                        row.days, set(known) | staged, folder, deadline, recheck
                    )
            except AuthorizationExpired:
                raise
            except Exception as exc:
                if folder == "INBOX":
                    raise
                folders[folder] = "missing" if isinstance(exc, FolderUnavailable) else "error"
                continue
            epoch, flags, fresh, retained = snapshot
            pending |= any((epoch, uid) in recheck and uid not in fresh for uid in flags)
            scans[folder] = (known, epoch, flags, fresh, retained)
            if folder != "INBOX":
                folders[folder] = "ready"
        with engine.begin() as c:
            if c.dialect.name == "sqlite":
                c.exec_driver_sql("BEGIN IMMEDIATE")
            if not c.scalar(select(a.c.id).where(guard).with_for_update()):
                return True
            # No IMAP calls under the lock. A move and both folder snapshots
            # must commit together, or a stale worker could delete local edits.
            if archive_enabled:
                preserve_moves(c, row.id, scans, candidates, folders.get("ARCHIVE") == "missing")
            for folder, scan in scans.items():
                # Deferred rows are already downloaded. Only unseen UIDs should
                # schedule another immediate fetch (not a missing Archive).
                for _, uid, _ in candidates.get(folder, []):
                    scan[2].pop(uid, None)
                pending |= reconcile(c, row.id, folder, *scan)
                added += sum((scan[1], uid) not in scan[0] for uid in scan[3])
            c.execute(
                a.update()
                .where(guard)
                .values(
                    folders=folders,
                    move_candidates=candidates,
                    inbox_cursor=inbox_cursor(row.inbox_cursor, scans["INBOX"], pending),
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
                    state=(
                        "Повторите вход"
                        if row.oauth
                        else "Обновите пароль EWS"
                        if row.protocol == "ews"
                        else "Обновите пароль IMAP"
                    )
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


def defer_archive_matches(c, account, scan, counts, candidates):
    """Wait for the archive snapshot before treating a possible return as new mail."""
    known, epoch, _, fresh, _ = scan
    pending = {
        uid: item["mime_sha256"]
        for uid, item in fresh.items()
        if (epoch, uid) not in known and item.get("mime_sha256")
    }
    if not pending:
        return
    # Only the current download batch is queried. An interrupted scan cannot
    # prove a move: keep the archive row and recheck both folders on recovery.
    matches = Counter(
        c.scalars(
            select(m.c.mime_sha256).where(
                m.c.account == account,
                m.c.folder == "ARCHIVE",
                m.c.mime_sha256.in_(set(pending.values())),
            )
        )
    )
    for uid, digest in pending.items():
        if matches[digest] == counts[digest] == 1:
            candidates.setdefault("INBOX", []).append((epoch, uid, digest))
            del fresh[uid]


def preserve_moves(c, account, scans, candidates, archive_missing):
    """Keep the original row and its foreign keys for unambiguous folder changes."""
    counts = Counter()
    missing = {}
    arrivals = {}
    incomplete = set()
    cached = {}
    for folder in ("INBOX", "ARCHIVE"):
        if folder not in scans:
            incomplete.add(folder)
            continue
        known, epoch, flags, fresh, retained = scans[folder]
        # A UID is immutable within its folder and UIDVALIDITY. Cache only the
        # digest until later batches have ruled out duplicates, never a body.
        cached[folder] = {
            uid: digest
            for old, uid, digest in candidates.pop(folder, [])
            if old == epoch and uid in flags and (epoch, uid) not in known
        }
        if any(
            (epoch, uid) not in known and uid not in fresh and uid not in cached[folder]
            for uid in flags
        ):
            incomplete.add(folder)
        for (old, uid), row in known.items():
            if not row.mime_sha256:
                continue
            counts[row.mime_sha256] += 1
            if old == epoch and uid not in flags and uid not in retained:
                missing[row.mime_sha256] = (folder, (old, uid), row)
        digests = {uid: item.get("mime_sha256") for uid, item in fresh.items()}
        for uid, digest in (cached[folder] | digests).items():
            if digest:
                counts[digest] += 1
                if (epoch, uid) not in known:
                    arrivals[digest] = (folder, uid)

    # Keep the original row editable while its destination is being scanned.
    for src, dst in (("INBOX", "ARCHIVE"), ("ARCHIVE", "INBOX")):
        if src in scans and incomplete:
            known, epoch, flags, _, _ = scans[src]
            for key in list(known):
                if key[0] == epoch and key[1] not in flags:
                    del known[key]
            if dst not in scans and not archive_missing:
                candidates[src] = [(epoch, uid, digest) for uid, digest in cached[src].items()]
                if dst == "ARCHIVE":
                    defer_archive_matches(c, account, scans[src], counts, candidates)

    for digest in missing.keys() & arrivals.keys():
        src, key, row = missing[digest]
        dst, uid = arrivals[digest]
        if src == dst or counts[digest] != 2:
            continue
        known, epoch, flags, fresh, _ = scans[dst]
        fresh.pop(uid, None)
        if incomplete:
            candidates.setdefault(dst, []).append((epoch, uid, digest))
            continue
        state = c.execute(
            select(m.c.analysis, m.c.task, m.c.subject, m.c.body)
            .where(m.c.account == account, m.c.id == row.id)
            .with_for_update()
        ).one()
        analysis = analyze(state.subject, state.body)
        if dst == "ARCHIVE":
            analysis.update(reply=False, requests=[])
        if "ai" in state.analysis:
            analysis["ai"] = state.analysis["ai"]
        task = state.task
        if task in (None, "предложено"):
            task = "предложено" if dst == "INBOX" and analysis["task"] else None
        c.execute(
            m.update()
            .where(m.c.account == account, m.c.id == row.id)
            .values(
                folder=dst,
                epoch=epoch,
                uid=uid,
                unread=int(flags[uid]),
                analysis=analysis,
                task=task,
            )
        )
        del scans[src][0][key]
        known[(epoch, uid)] = row


def recover_reply(c, account, subject, draft):
    """Keep saved text without guessing a recipient or linking a different message."""
    title = " ".join((subject or "").split())
    text = draft.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "\ufffd")

    def render(part):
        return escape(part, quote=False).replace("\n", "<br>")

    # A 12k plain reply can exceed the editor's 40k HTML limit after escaping.
    parts = [render(text)]
    if len(parts[0]) > 40000:
        parts = [render(text[i : i + 6000]) for i in range(0, len(text), 6000)]
    for i, body in enumerate(parts, 1):
        suffix = f" ({i}/{len(parts)})" if len(parts) > 1 else ""
        content = dict(to="", cc="", bcc="", references=[], subject=title[:480] + suffix, html=body)
        c.execute(
            letters.insert().values(
                id=secrets.token_hex(16),
                account=account,
                content=content,
                recovered_subject=title,
                files=[],
                revision=1,
                updated=now(),
            )
        )


def reconcile(c, account, folder, known, epoch, flags, fresh, retained):
    for (old, uid), r in known.items():
        if old == epoch and uid in retained:
            # Check edits at deletion time, not before the IMAP round trip.
            c.execute(
                m.delete().where(
                    m.c.id == r.id,
                    (m.c.draft.is_(None)) | (m.c.draft == ""),
                    m.c.local_folder.is_(None),
                    m.c.local_unread.is_(None),
                    (m.c.task.is_(None)) | (m.c.task == "предложено"),
                    m.c.category.is_(None),
                    ~select(memory.c.id).where(memory.c.message == r.id).exists(),
                    ~select(events.c.id).where(events.c.message == r.id).exists(),
                )
            )
        elif old != epoch or uid not in flags:
            # Capture the last committed edit atomically, after preserve_moves.
            removed = c.execute(
                m.delete()
                .where(m.c.account == account, m.c.id == r.id)
                .returning(m.c.subject, m.c.draft)
            ).one_or_none()
            if removed and removed.draft:
                recover_reply(c, account, removed.subject, removed.draft)
        elif r.unread != flags[uid]:
            c.execute(m.update().where(m.c.id == r.id).values(unread=int(flags[uid])))
    for uid, item in fresh.items():
        if (epoch, uid) in known:
            c.execute(
                m.update()
                .where(m.c.id == known[epoch, uid].id)
                .values(mime_sha256=item["mime_sha256"])
            )
            continue
        c.execute(m.insert().values(**record(account, epoch, uid, flags[uid], item, folder)))
    return any((epoch, i) not in known and i not in fresh for i in flags)


def outbox():
    from .compose import dispatch_due

    while True:
        try:
            if not dispatch_due():
                time.sleep(1)
        except Exception:
            print('{"event":"outbox_unavailable"}', flush=True)
            time.sleep(5)


def run(heartbeat=False):
    # A slow mailbox sync must not block cancellation or scheduled delivery.
    threading.Thread(target=outbox, name="outbox", daemon=True).start()
    if engine.dialect.name == "sqlite":
        threading.Thread(target=sync_loop, name="second-mailbox", daemon=True).start()
    sync_loop(heartbeat)


def sync_loop(heartbeat=False):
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
