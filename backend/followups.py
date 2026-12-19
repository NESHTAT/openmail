"""Local, reversible inferences over the synchronized part of one mailbox."""

import re
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses
from functools import lru_cache

from sqlalchemy import case, select

from .db import accounts, messages, visible_folder
from .memory import entries

PROMISE = re.compile(
    r"\b(?:обещаю|беру на себя|пришлю|отправлю|подготовлю|вернусь|проверю|согласую|"
    r"оплачу|подпишу|сделаю|передам|перешлю|отвечу|позвоню|уточню|предоставлю|"
    r"завершу|исправлю|доработаю|вышлю|подтвержу|напишу|пришл[её]м|отправим|подготовим|"
    r"(?:i|we)(?: will|['’]ll) (?:send|review|confirm|prepare|call|deliver|check|reply|follow up))\b",
    re.I,
)
UNCERTAIN = re.compile(
    r"\b(?:не|если|возможно|наверное|постараюсь|попробую|может быть|вряд ли|"
    r"if|not|maybe|won['’]t)\b|[?«»“”\"]",
    re.I,
)
HISTORY = re.compile(
    r"^(?:on .{1,500} wrote:|.{1,500} (?:на)?писал[аи]?:|[- ]*(?:original message|"
    r"исходное сообщение|пересылаемое сообщение|forwarded message)|от кого:|от:|from:|--$)",
    re.I,
)
REQUEST = re.compile(
    r"\?|\b(?:прошу|пришлите|уточните|подтвердите|сообщите|"
    r"проверьте|согласуйте|жду ответа|дайте знать|please|could you)\b",
    re.I,
)
AUTO = re.compile(
    r"^(?:re:\s*)?(?:автоответ|автоматический ответ|out of office|"
    r"automatic reply|delivery status notification|undeliverable)",
    re.I,
)


def outgoing(body):
    promises = []
    question = ""
    for line in body.splitlines():
        line = line.strip()
        if not line or line.startswith((">", "|")):
            continue
        if HISTORY.match(line):
            break
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            if not sentence or len(sentence) > 1000:
                continue
            if REQUEST.search(sentence) and not re.search(
                r"ответ не нужен|не нужно|не надо|no reply needed", sentence, re.I
            ):
                question = sentence
            if (
                len(promises) < 8
                and PROMISE.search(sentence)
                and not UNCERTAIN.search(sentence)
                and sentence not in promises
            ):
                promises.append(sentence)
    return promises, question


def correspondents(value):
    try:
        addresses = {
            address.casefold(): name.strip()
            for name, address in getaddresses([value])
            if address.count("@") == 1 and not address.startswith("@") and not address.endswith("@")
        }
    except ValueError:
        addresses = {}
    if not addresses and value.strip() and "@" not in value:
        return {value.strip().casefold(): value.strip()}
    return addresses


def annotate_batches(batches, notes):
    """Newest first. Match replies only within a thread and with the same correspondent."""
    recorded = {(n.message, n.quote) for n in notes if n.kind == "mine" and n.part is None}
    latest = {}
    contacts = lru_cache(maxsize=512)(correspondents)
    for rows in batches:
        annotate(rows, recorded, latest, contacts)
        yield rows


def annotate(rows, recorded, latest, contacts):
    for row in rows:
        folder = row["folder"]
        if folder not in ("INBOX", "SENT", "ARCHIVE"):
            continue
        sent = folder == "SENT"
        row["contacts"] = contacts(row["recipients"] if sent else row["sender"])
        analysis = row["analysis"] = dict(row["analysis"])
        if AUTO.search(row["subject"]):
            analysis["reply"] = False
            continue
        if sent:
            promises, request = outgoing(row["body"])
            analysis["promises"] = [q for q in promises if (row["id"], q) not in recorded]
        thread = row["thread"]
        when = row["received"]
        people = set(row["contacts"])
        if not thread or not when:
            if sent and request:
                analysis["waiting"] = request
            continue
        pending = []
        for person in people:
            key = (thread, person, sent)
            newer = latest.get((thread, person, not sent))
            if not newer or newer <= when:
                pending.append(person)
            latest[key] = max(latest.get(key, 0), when)
        if sent and request and pending:
            analysis["waiting"] = request
            if len(people) > 1:
                row["pending_contacts"] = sorted(pending)
                analysis["waitingFor"] = ", ".join(row["pending_contacts"])
        if not sent and people and not pending:
            analysis["reply"] = False
    return rows


def scan(db, owner, account, *, period=None, search_body=False):
    notes = db.execute(entries(owner, account)).all()
    stmt = (
        select(
            messages.c.id,
            visible_folder.label("folder"),
            messages.c.subject,
            messages.c.sender,
            messages.c.recipients,
            messages.c.thread,
            messages.c.received,
            messages.c.analysis,
            messages.c.body
            if search_body
            else case((messages.c.folder == "SENT", messages.c.body), else_="").label("body"),
        )
        .join(accounts)
        .where(
            accounts.c.owner == owner,
            messages.c.account == account,
            visible_folder.in_(["INBOX", "SENT", "ARCHIVE"]),
        )
        .order_by(messages.c.received.desc(), messages.c.id)
    )
    if period or search_body:
        stmt = stmt.add_columns(messages.c.draft, messages.c.files, messages.c.task)
    if period:
        stmt = stmt.where(messages.c.received.between(*period))
    rows = [dict(row) for row in db.execute(stmt).mappings()]
    return next(annotate_batches([rows], notes)), notes


def inferred_cards(rows):
    cards = []
    for row in rows:
        for i, quote in enumerate(row["analysis"].get("promises", [])):
            cards.append(
                dict(
                    id=row["id"],
                    key=f"possible:{row['id']}:{i}",
                    subject=row["subject"],
                    label="Возможное обещание · проверьте",
                    text=f"Кому: {row['recipients']}\n«{quote}»",
                )
            )
    return cards


def sent_hint(db, owner, account):
    folders = (
        db.scalar(
            select(accounts.c.folders).where(accounts.c.owner == owner, accounts.c.id == account)
        )
        or {}
    )
    if folders.get("SENT") != "ready":
        return "\nДля актуальной проверки включите синхронизацию «Отправленных»."
    return ""


def report(db, owner, account, mode, offset, minutes=0, *, suppliers=False):
    rows, notes = scan(db, owner, account)
    now = datetime.now(timezone(timedelta(minutes=minutes)))
    day = now.date().isoformat()
    since = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    today = [r for r in rows if since <= (r["received"] or 0) <= now.timestamp()]
    incoming = [r for r in today if r["folder"] == "INBOX"]
    sent = [r for r in today if r["folder"] == "SENT"]
    needs = [r for r in rows if r["folder"] == "INBOX" and r["analysis"]["reply"]]
    waiting = [r for r in rows if r["analysis"].get("waiting")]
    if suppliers:
        waiting = [
            r
            for r in waiting
            if re.search(
                r"\b(?:поставщик|поставк|поставок|отгрузк|закупк)\w*",
                "\n".join([r["subject"], r["recipients"], r["body"]]),
                re.I,
            )
        ]
    possible = inferred_cards(rows)
    active = [n for n in notes if n.kind == "mine" and n.state == "active"]
    deadlines = [n for n in active if n.due and n.due <= day]
    hint = sent_hint(db, owner, account)
    if suppliers:
        hint = (
            "\nОтбор по словам о поставщиках, поставках, отгрузках и закупках в отправленных письмах."
            + hint
        )
    cards = []
    if mode == "daily":
        reply = (
            f"Сегодня, {now:%d.%m}: входящих — {len(incoming)}, важных — "
            f"{sum(bool(r['analysis']['important']) for r in incoming)}, загружено отправленных — {len(sent)}.\n"
            f"По всей загруженной почте: ждут вашего ответа — {len(needs)}, "
            f"вы ждёте ответа — {len(waiting)}.\n"
            f"Срок сегодня — {sum(n.due == day for n in deadlines)}, просрочено — "
            f"{sum(n.due < day for n in deadlines)}. Возможных обещаний — {len(possible)}."
        )
    elif mode == "both":
        reply = f"Ждут вашего ответа: {len(needs)}. Вы ждёте ответа: {len(waiting)}."
    elif mode == "promises":
        reply = f"Подтверждённых открытых обязательств: {len(active)}. Возможных обещаний в отправленных: {len(possible)}."
    elif mode == "waiting":
        reply = (
            f"Ваших писем с вопросами или просьбами без ответа: {len(waiting)}."
            if waiting
            else "Не нашёл исходящих вопросов без ответа."
        )
    else:
        reply = f"По загруженной переписке вашего ответа ждут: {len(needs)}."
    if mode in ("daily", "promises"):
        for n in deadlines if mode == "daily" else active:
            late = bool(n.due and n.due < day)
            cards.append(
                dict(
                    id=n.message,
                    key=n.id,
                    part=n.part,
                    subject=n.subject,
                    label=("Просрочено" if late else "Моё обязательство")
                    + (" · " + n.due if n.due else ""),
                    text=n.note,
                    late=late,
                )
            )
        cards.extend(possible)
    if mode in ("daily", "needs", "both"):
        for r in needs:
            cards.append(
                dict(
                    id=r["id"],
                    key="reply:" + r["id"],
                    subject=r["subject"],
                    label="Ждут вашего ответа",
                    text=r["sender"] + "\n" + r["analysis"]["summary"],
                )
            )
    if mode in ("daily", "waiting", "both"):
        for r in waiting:
            cards.append(
                dict(
                    id=r["id"],
                    key="wait:" + r["id"],
                    subject=r["subject"],
                    label="Жду ответа",
                    text=r["analysis"].get("waitingFor", r["recipients"])
                    + "\n"
                    + r["analysis"]["waiting"],
                )
            )
    if mode == "daily":
        for r in incoming:
            if not r["analysis"]["reply"]:
                cards.append(
                    dict(
                        id=r["id"],
                        subject=r["subject"],
                        label="Важное" if r["analysis"]["important"] else "Сегодня",
                        text=r["sender"] + "\n" + r["analysis"]["summary"],
                    )
                )
    return dict(reply=reply + hint, sources=cards[offset : offset + 10], total=len(cards))
