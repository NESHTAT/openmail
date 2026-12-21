"""Local, reversible inferences over the synchronized part of one mailbox."""

import re
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses
from functools import lru_cache

from sqlalchemy import case, select

from .db import accounts, messages, visible_folder
from .intelligence import (
    AUTO,
    DIRECT,
    NEGATED,
    NO_REPLY,
    PLEASE,
    POLITE,
    indirect_request,
    request_sentences,
)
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
    r"надеюсь|надеемся|скорее всего|вероятно|думаю|думаем|полагаю|попробовать|"
    r"постараться|сомневаюсь|пожалуй|наверно|"
    r"if|not|maybe|won['’]t|hope|hopefully|perhaps|probably|possibly|"
    r"i think|we think|might|try to)\b|^может\s*,|[?«»“”\"]",
    re.I,
)
REQUEST = re.compile(
    r"\?|\b(?:уточните|сообщите|жду ответа|дайте знать|"
    r"please\s+(?:reply|respond|provide|let me know|share|advise|return|sign))\b",
    re.I,
)


SEND = re.compile(
    r"(?:(?:я )?(?:пришлю|отправлю|вышлю)|(?:мы )?(?:пришл[её]м|отправим)) (?P<ru>.+)"
    r"|(?:i|we)(?: will|['’]ll) send (?P<en>.+)"
)
SEND_STATUS = re.compile(
    r"(?P<before>.+?) (?:я )?уже (?:отправил|прислал)а?"
    r"|(?:я )?уже (?:отправил|прислал)а? (?P<after>.+)"
    r"|мы уже отправили (?P<plural>.+)"
    r"|(?P<unneeded>.+) отправлять больше не нужно"
    r"|отправку (?P<cancelled>.+) отменяю"
    r"|передумала?, не (?:пришлю|отправлю) (?P<withdrawn>.+)"
    r"|(?:i|we) (?:already sent|have already sent) (?P<en>.+)"
    r"|(?:i|we) will not send (?P<withdrawn_en>.+) after all"
)
# Only known case pairs: stripping a final letter could change the object.
CANCELLED_OBJECTS = {"договора": "договор", "отчёта": "отчёт", "счёта": "счёт", "акта": "акт"}
OBJECT_WORD = r"[^\W_]+(?:-[^\W_]+)*"
SIMPLE_OBJECT = re.compile(rf"{OBJECT_WORD}(?: {OBJECT_WORD}){{0,3}}")
AMBIGUOUS_OBJECT = re.compile(
    r"\b(?:я|мы|он|она|они|и|или|но|не|если|что|уже|ещё|еще|сегодня|завтра|вчера|"
    r"до|к|в|на|после|через|позже|"
    r"i|we|he|she|they|and|or|but|not|if|already|today|tomorrow|yesterday|by|on|later)\b"
)


def _send_object(pattern, original, sentence):
    # Masked titles of equal length are indistinguishable. Leave them unresolved.
    if original != sentence:
        return None
    text = " ".join(sentence.casefold().split()).removesuffix(".").removesuffix("!")
    match = pattern.fullmatch(text)
    if not match:
        return None
    obj = match[match.lastgroup]
    english = match.lastgroup in ("en", "withdrawn_en")
    if pattern is SEND:
        obj = obj.removesuffix(" tomorrow" if english else " завтра")
    if match.lastgroup == "cancelled":
        obj = CANCELLED_OBJECTS.get(obj, "")
    if (
        SIMPLE_OBJECT.fullmatch(obj)
        and not AMBIGUOUS_OBJECT.search(obj)
        and not PROMISE.search(obj)
    ):
        if english:
            return ("we" if text.startswith("we") else "i", obj)
        return ("мы" if text.startswith(("мы ", "пришлем ", "пришлём ", "отправим ")) else "я", obj)
    return None


def outgoing(body):
    promises = {}
    question = ""
    for original, sentence in request_sentences(body):
        if len(original) > 1000:
            continue
        if NO_REPLY.fullmatch(sentence):
            question = ""
            continue
        if not NEGATED.search(sentence) and (
            REQUEST.search(sentence)
            or DIRECT.search(sentence)
            or PLEASE.search(sentence)
            or POLITE.match(sentence)
            or indirect_request(sentence)
        ):
            question = original
        if promises:
            closed = _send_object(SEND_STATUS, original, sentence)
            # One status cannot resolve multiple deliveries with different deadlines.
            if closed and list(promises.values()).count(closed) == 1:
                promises = {quote: key for quote, key in promises.items() if key != closed}
        if (
            len(promises) < 8
            and PROMISE.search(sentence)
            and not UNCERTAIN.search(sentence)
            and original not in promises
        ):
            promises[original] = _send_object(SEND, original, sentence)
    return list(promises), question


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


def reminder_draft(question, saved):
    return dict(
        reminder=True,
        saved=bool(saved),
        draft=saved
        or f"Здравствуйте! Возвращаюсь к вопросу: «{question}». Подскажите, пожалуйста, когда сможете ответить?",
    )


def report(db, owner, account, mode, offset, minutes=0, *, suppliers=False, days=None):
    rows, notes = scan(db, owner, account)
    now = datetime.now(timezone(timedelta(minutes=minutes)))
    # Match replies before filtering: a recent answer can close an older question.
    if days is not None:
        cutoff = now.timestamp() - days * 86400
        rows = [r for r in rows if 0 < (r["received"] or 0) < cutoff]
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
    if days is not None:
        hint = f"\nБез ответа больше {days} сут. Сначала самые старые письма." + hint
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
                    _question=r["analysis"]["waiting"],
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
    if days is not None:
        received = {r["id"]: r["received"] for group in (needs, waiting) for r in group}
        cards.sort(key=lambda card: received[card["id"]])
        for card in cards[offset : offset + 10]:
            stamp = received[card["id"]]
            age = int((now.timestamp() - stamp) // 86400)
            date = datetime.fromtimestamp(stamp, now.tzinfo)
            card["label"] += f" · {age} сут. · {date:%d.%m.%Y}"
    page = cards[offset : offset + 10]
    # Fetch draft text only for outgoing reminders on the requested page.
    reminders = {c["id"]: c for c in page if "_question" in c}
    if reminders:
        saved = dict(
            db.execute(
                select(messages.c.id, messages.c.draft)
                .join(accounts)
                .where(
                    accounts.c.owner == owner,
                    messages.c.account == account,
                    visible_folder == "SENT",
                    messages.c.id.in_(list(reminders)),
                )
            ).all()
        )
        for mid, card in reminders.items():
            question = card.pop("_question")
            if mid in saved:
                card.update(reminder_draft(question, saved[mid]))
    return dict(reply=reply + hint, sources=page, total=len(cards))
