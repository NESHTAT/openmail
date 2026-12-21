"""Local, reversible inferences over the synchronized part of one mailbox."""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from email.utils import getaddresses
from functools import lru_cache

from sqlalchemy import case, select

from .db import accounts, messages, visible_folder
from .deadlines import promise_date, split_deadline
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
    r"постараться|сомневаюсь|пожалуй|наверно|при удаче|"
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
RU_DAYS = {
    "понедельника": "понедельник",
    "вторника": "вторник",
    "среды": "среду",
    "четверга": "четверг",
    "пятницы": "пятницу",
    "субботы": "субботу",
    "воскресенья": "воскресенье",
}
RU_DAY = "|".join(RU_DAYS.values())
EN_DAY = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
SEND_DAY = re.compile(rf" (?:сегодня|завтра|today|tomorrow|во? ({RU_DAY})|on ({EN_DAY}))$")
RESCHEDULE = (
    ("ru", re.compile(rf"(.+) не во? (?P<old>{RU_DAY}), а во? (?P<new>{RU_DAY})")),
    ("ru", re.compile(rf"(.+) во? (?P<new>{RU_DAY}) вместо (?P<old>{'|'.join(RU_DAYS)})")),
    ("en", re.compile(rf"(.+) on (?P<new>{EN_DAY}) instead of (?P<old>{EN_DAY})")),
)
SEND_STATUS = re.compile(
    r"(?P<before>.+?) (?:я )?уже (?:отправил|прислал|выслал)а?"
    r"|(?:я )?(?:уже )?(?:отправил|прислал|выслал)а? (?P<after>.+)"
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
    if pattern is SEND:
        if parsed := split_deadline(text):
            text = parsed[0]
        else:
            text = re.sub(r"^(?:today|tomorrow) ", "", text)
    match = pattern.fullmatch(text)
    if not match:
        return None
    obj = match[match.lastgroup]
    english = match.lastgroup in ("en", "withdrawn_en")
    if pattern is SEND:
        obj = SEND_DAY.sub("", obj)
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


def _reschedule(original, sentence):
    if original != sentence or not re.search(r"\b(?:не|вместо|instead)\b", sentence, re.I):
        return None
    text = " ".join(sentence.casefold().split()).removesuffix(".").removesuffix("!")
    for language, pattern in RESCHEDULE:
        match = pattern.fullmatch(text)
        if not match:
            continue
        base = match[1]
        send = SEND.fullmatch(base)
        if not send or send.lastgroup != language or UNCERTAIN.search(base):
            return None
        delivery = _send_object(SEND, base, base)
        old = RU_DAYS.get(match["old"], match["old"])
        if delivery and delivery[1] == send[language] and old != match["new"]:
            return delivery, old, match["new"]
    return None


def _promised_day(quote):
    # A previous change may itself be superseded by a later one.
    if change := _reschedule(quote, quote):
        return change[2]
    text = " ".join(quote.casefold().split()).removesuffix(".").removesuffix("!")
    match = SEND_DAY.search(text)
    return (match[1] or match[2]) if match else None


def outgoing(body):
    promises, question, _, _ = _outgoing(body)
    return list(promises), question


def _unique_promise(promises, delivery, old_day):
    matches = [
        quote
        for quote, key in promises.items()
        if key == delivery and (old_day is None or _promised_day(quote) == old_day)
    ]
    return matches[0] if len(matches) == 1 else None


def _outgoing(body):
    promises = {}
    deliveries = set()
    # None resolves any date; a reschedule supersedes only the specified old weekday.
    statuses = {}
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
        change = _reschedule(original, sentence)
        closed = change[0] if change else _send_object(SEND_STATUS, original, sentence)
        if closed:
            old_day = change[1] if change else None
            if closed in deliveries:
                if quote := _unique_promise(promises, closed, old_day):
                    del promises[quote]
            elif not change or len(promises) < 8:
                # Never hide a previous promise when the new quote exceeds the display limit.
                statuses.setdefault(closed, old_day)
        if change:
            deliveries.add(closed)
            if len(promises) < 8:
                promises[original] = closed
            continue
        if PROMISE.search(sentence) and not UNCERTAIN.search(sentence) and original not in promises:
            delivery = _send_object(SEND, original, sentence)
            if delivery:
                deliveries.add(delivery)
            elif re.search(
                r"\b(?:пришлю|отправлю|вышлю|пришл[её]м|отправим|send)\b", sentence, re.I
            ):
                deliveries.add(None)
            if len(promises) < 8:
                promises[original] = delivery
    return promises, question, deliveries, statuses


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


@dataclass
class _DeliveryHistory:
    newer: dict = field(default_factory=dict)
    same_time: set = field(default_factory=set)
    timestamp: int | None = None
    pending: dict = field(default_factory=dict)

    def finish(self):
        # Only commit a match once all competing promises at this timestamp are known.
        for analysis, quote in self.pending.values():
            if quote in analysis["promises"]:
                analysis["promises"].remove(quote)
        self.pending.clear()
        self.same_time.clear()


def annotate_batches(batches, notes):
    """Newest first. Match replies only within a thread and with the same correspondent."""
    recorded = {(n.message, n.quote) for n in notes if n.kind == "mine" and n.part is None}
    latest = {}
    history = _DeliveryHistory()
    contacts = lru_cache(maxsize=512)(correspondents)
    batches = iter(batches)
    held = None
    rows = next(batches, None)
    while rows is not None:
        annotate(rows, recorded, latest, contacts, history)
        following = next(batches, None) if history.pending else None
        if history.pending and (not following or following[0]["received"] != history.timestamp):
            history.finish()
        if held is not None:
            # Keep suggestions if a tie spans more than two batches rather than buffering them all.
            if held[-1]["received"] == history.timestamp:
                history.pending.clear()
            yield held
        held = rows if rows and history.pending else None
        if held is None:
            yield rows
        rows = following if following is not None else next(batches, None)


def _single_address(value):
    # contacts drops invalid entries and merges duplicates; require one raw mailbox.
    try:
        ((_, address),) = getaddresses([value or ""])
    except ValueError:
        return None
    if re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+", address):
        return address.casefold()
    return None


def _match_deliveries(row, promises, deliveries, statuses, history):
    thread, when = row["thread"], row["received"]
    if not thread or not thread.strip() or (when or 0) <= 0:
        return
    sender = _single_address(row["sender"])
    recipient = _single_address(row["recipients"])
    if not sender or not recipient:
        return
    scope = (thread, sender, recipient)
    if None in deliveries:
        # An ambiguous intervening send must not let a status skip to an older promise.
        history.newer.pop(scope, None)
    # Consume even on ambiguity or local closure: never skip over a nearer promise.
    for delivery in deliveries:
        repeated = (scope, delivery) in history.same_time
        history.same_time.add((scope, delivery))
        event = history.newer.get(scope, {}).pop(delivery, None)
        history.pending.pop((scope, delivery), None)
        if event and event[0] > when:
            if quote := _unique_promise(promises, delivery, event[1]):
                history.pending[scope, delivery] = (row["analysis"], quote)
        # A change is both a new promise and a reference to the previous weekday.
        if statuses.get(delivery) and not repeated and not (event and event[0] == when):
            history.newer.setdefault(scope, {})[delivery] = (when, statuses[delivery])
    # Never carry a status past a competing promise with the same timestamp.
    for delivery in statuses:
        if (scope, delivery) not in history.same_time:
            history.newer.setdefault(scope, {})[delivery] = (when, None)


def annotate(rows, recorded, latest, contacts, history):
    for row in rows:
        if history.timestamp != row["received"]:
            history.finish()
            history.timestamp = row["received"]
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
            promises, request, deliveries, closed = _outgoing(row["body"])
            if deliveries or closed:
                _match_deliveries(row, promises, deliveries, closed, history)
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


def inferred_cards(rows, tz=UTC):
    cards = []
    for row in rows:
        for i, quote in enumerate(row["analysis"].get("promises", [])):
            due = promise_date(quote, row["received"], tz)
            label = "Возможное обещание · проверьте"
            if due:
                label += f" срок: {due:%d.%m.%Y}"
            cards.append(
                dict(
                    id=row["id"],
                    key=f"possible:{row['id']}:{i}",
                    subject=row["subject"],
                    label=label,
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
    possible = inferred_cards(rows, now.tzinfo) if mode in ("daily", "promises") else []
    active = [n for n in notes if n.kind == "mine" and n.state == "active"]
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
        tomorrow = (now.date() + timedelta(days=1)).isoformat()
        horizon = (now.date() + timedelta(days=3)).isoformat()
        deadlines = sorted(
            (n for n in active if n.due and n.due <= horizon),
            key=lambda n: (n.due, n.id),
        )
        reply = (
            f"Сегодня, {now:%d.%m}: входящих — {len(incoming)}, важных — "
            f"{sum(bool(r['analysis']['important']) for r in incoming)}, загружено отправленных — {len(sent)}.\n"
            f"По всей загруженной почте: ждут вашего ответа — {len(needs)}, "
            f"вы ждёте ответа — {len(waiting)}.\n"
            f"Срок сегодня — {sum(n.due == day for n in deadlines)}, просрочено — "
            f"{sum(n.due < day for n in deadlines)}. На ближайшие 3 дня — "
            f"{sum(n.due > day for n in deadlines)}.\nВозможных обещаний — {len(possible)}."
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
    future_cards = []
    ordinary_needs = []
    if mode in ("daily", "promises"):
        for n in deadlines if mode == "daily" else active:
            late = bool(n.due and n.due < day)
            label = "Просрочено" if late else "Моё обязательство"
            target = cards
            if mode == "daily" and not late:
                if n.due == day:
                    label = "Срок сегодня"
                else:
                    label = "Срок завтра" if n.due == tomorrow else "Ближайший срок"
                    target = future_cards
            target.append(
                dict(
                    id=n.message,
                    key=n.id,
                    part=n.part,
                    subject=n.subject,
                    label=label + (" · " + n.due if n.due else ""),
                    text=n.note,
                    late=late,
                )
            )
    if mode in ("daily", "needs", "both"):
        for r in needs:
            important = mode == "daily" and r["analysis"]["important"]
            target = ordinary_needs if mode == "daily" and not important else cards
            target.append(
                dict(
                    id=r["id"],
                    key="reply:" + r["id"],
                    subject=r["subject"],
                    label="Важное · ждут вашего ответа" if important else "Ждут вашего ответа",
                    text=r["sender"] + "\n" + r["analysis"]["summary"],
                )
            )
    cards.extend(future_cards)
    cards.extend(ordinary_needs)
    cards.extend(possible)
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
