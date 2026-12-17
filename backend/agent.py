"""Read-only local tools. Only the authenticated user's question selects a tool."""

import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from .db import accounts, documents, memory
from .db import messages as m
from .followups import inferred_cards, report, scan
from .memory import entries


def weekly_review(db, owner, account, offset):
    now = datetime.now(UTC)
    today = now.date().isoformat()
    start = int((now - timedelta(days=7)).timestamp())
    end = int(now.timestamp())
    recent = m.c.received.between(start, end)
    notes = (
        entries(owner, account)
        .add_columns(m.c.received, m.c.sender, m.c.draft)
        .where(
            memory.c.kind == "mine",
            recent | ((memory.c.state == "active") & (memory.c.due < today)),
        )
    )
    cards = []
    overdue = promises = requests = scanned = 0
    confirmed = set()
    for r in db.execute(notes):
        if r.part is None:
            confirmed.add((r.message, r.quote))
        if r.state != "active":
            continue
        late = bool(r.due and r.due < today)
        overdue += late
        promises += 1
        label = "Просрочено" if late else "Моё обязательство"
        if r.due:
            label += " · " + ".".join(reversed(r.due.split("-")))
        if not r.received or not start <= r.received <= end:
            label += " · ранее"
        cards.append(
            dict(
                id=r.message,
                key=r.id,
                part=r.part,
                subject=r.subject,
                label=label,
                late=late,
                text=f"{r.sender}\n{r.note}\n«{r.quote}»",
                draft=r.draft or suggestion(r.subject, late),
                saved=bool(r.draft),
            )
        )
    stmt = (
        select(m.c.id, m.c.subject, m.c.sender, m.c.analysis, m.c.task, m.c.draft)
        .join(accounts)
        .where(accounts.c.owner == owner, m.c.account == account, m.c.folder == "INBOX", recent)
        .order_by(m.c.received.desc(), m.c.id)
    )
    for r in db.execute(stmt):
        scanned += 1
        items = r.analysis.get("requests") or (
            [r.analysis["task"]] if r.analysis.get("task") else []
        )
        if r.task not in ("предложено", "принято"):
            items = items[1:]
        items = [item for item in items if (r.id, item) not in confirmed]
        if not items:
            continue
        requests += len(items)
        cards.append(
            dict(
                id=r.id,
                subject=r.subject,
                label="Входящие просьбы",
                text=r.sender + "\n" + "\n".join("• " + item for item in items),
                draft=r.draft or suggestion(r.subject, False),
                saved=bool(r.draft),
            )
        )
    rows, _ = scan(db, owner, account)
    sent = [r for r in rows if r["folder"] == "SENT" and start <= (r["received"] or 0) <= end]
    candidates = inferred_cards(sent)
    cards.extend(candidates)
    reply = (
        f"За 7 дней проверено писем: {scanned} входящих, {len(sent)} отправленных.\n"
        f"Открытых обязательств: {promises}, из них просрочено: {overdue}.\n"
        f"Отдельных просьб: {requests}.\n\n"
        "Учитываю подтверждённые обязательства по этим письмам и все прежние просрочки (UTC). "
        f"Возможных обещаний в отправленных: {len(candidates)}."
    )
    return {"reply": reply, "sources": cards[offset : offset + 10], "total": len(cards)}


def suggestion(subject, late):
    topic = f"по теме «{subject[:180]}»" if subject else "по вашему письму"
    if late:
        return f"Здравствуйте! Возвращаюсь к вопросу {topic}. Первоначальный срок прошёл. Подскажите, пожалуйста, какой новый срок вам подойдёт?"
    if re.search(r"сч[её]т|оплат", subject, re.I):
        return f"Здравствуйте! Спасибо за письмо {topic}. Подскажите, пожалуйста, до какой даты нужно согласовать оплату?"
    if re.search(r"макет|дизайн", subject, re.I):
        return f"Здравствуйте! Спасибо за материалы {topic}. Где удобнее оставить комментарии — прямо в макете или ответным письмом?"
    return f"Здравствуйте! Спасибо за письмо {topic}. Подскажите, пожалуйста, в каком формате вам удобнее получить результат?"


def mailbox_report(db, owner, account, question, offset, timezone_minutes):
    q = question.strip().casefold().rstrip("?!., ")
    if "без ответа" in q and not re.search(r"исходящ|отправлен|входящ|кому|кто", q):
        return report(db, owner, account, "both", offset, timezone_minutes)
    if "без ответа" in q and "входящ" in q:
        return report(db, owner, account, "needs", offset, timezone_minutes)
    if re.search(
        r"кто (?:мне )?(?:ещ[её] |до сих пор )?не ответил|от кого (?:я )?жду|жду ответа|(?:исходящ|отправлен).*без ответа|мне не ответил",
        q,
    ):
        return report(db, owner, account, "waiting", offset, timezone_minutes)
    if re.search(
        r"кому (?:я )?(?:ещ[её] )?не ответил|кому (?:мне )?(?:надо |нужно |пора )?ответить|что требует ответа|жд(?:ут|[её]т) (?:моего )?ответа",
        q,
    ):
        return report(db, owner, account, "needs", offset, timezone_minutes)
    if re.search(r"недел|(?:7|семь) дней", q) and re.search(
        r"разбор|разбери|обещан|обещал|обязательств|просроч|подготовь ответ|черновик", q
    ):
        return weekly_review(db, owner, account, offset)
    if re.search(
        r"сводк|дайджест|итоги дня|что (?:нового )?сегодня|daily digest", q
    ) and not re.search(r"недел|7 дней", q):
        return report(db, owner, account, "daily", offset, timezone_minutes)
    if re.search(r"обещал|мои обещания|мои обязательства|что я обещаю", q):
        return report(db, owner, account, "promises", offset, timezone_minutes)


def chat(db, owner, account, question, current, previous, offset=0, timezone_minutes=0):
    """Resolve follow-ups only against messages in this user's selected mailbox."""
    q = question.strip().casefold().rstrip("?!., ")

    def say(text, sources=None):
        return {"reply": text, "sources": sources or []}

    if not q:
        return say("Напишите вопрос о почте.")
    review = mailbox_report(db, owner, account, question, offset, timezone_minutes)
    if review:
        return review
    if re.fullmatch(
        r"(привет|здравствуй(?:те)?|добрый день|как дела|помощь|что (ты )?умеешь|кто ты|hello|hi)(,? пиксель)?",
        q,
    ):
        return say(
            "Я Пиксель. Могу найти письмо, показать поручения и напомнить, кому вы обещали ответить. Попробуйте «Найди Орбита» или «О чём это письмо?»"
        )
    if re.fullmatch(r"(спасибо|благодарю|thanks)(,? пиксель)?", q):
        return say("Пожалуйста! Если хотите, разберём ещё одно письмо.")

    ordinal = re.search(r"\b(перв|втор|трет|последн)\w*\b", q)
    if re.search(
        r"подробнее|расскажи о|о ч[её]м|кто (написал|отправил|отправитель)|кратко|перескажи|что (от меня )?(хотят|просят)|что ответить|в этом письме|это письмо|что в н[её]м",
        q,
    ) or (ordinal and previous):
        target = current
        if ordinal and previous:
            index = {"перв": 0, "втор": 1, "трет": 2, "последн": -1}[ordinal[1]]
            if index >= len(previous):
                return say("В предыдущей подборке нет такого письма.")
            target = previous[index]
        elif previous and not re.search(r"это(?:м)? письм|открыт|текущ", q):
            target = previous[0]
        if not target:
            return say("Откройте письмо или сначала найдите его через чат.")
        row = db.execute(
            select(m)
            .join(accounts)
            .where(accounts.c.owner == owner, m.c.account == account, m.c.id == target)
        ).first()
        if not row:
            return say("Это письмо недоступно. Попробуйте выбрать другое.")
        summary = row.analysis["summary"] or row.subject
        tasks = row.analysis.get("requests") or (
            [row.analysis["task"]] if row.analysis.get("task") else []
        )
        if "кто " in q:
            answer = f"Отправитель: {row.sender}."
        elif "что ответить" in q:
            answer = (
                row.draft
                or f"Вариант ответа:\nЗдравствуйте! Спасибо за письмо «{row.subject}». Подскажите, пожалуйста, какие детали важно учесть?"
            )
        elif "просят" in q or "хотят" in q:
            answer = (
                "\n".join(f"• {task}" for task in tasks) or "Не нашёл явных просьб в этом письме."
            )
        elif "вложен" in q:
            answer = ", ".join(row.files) or "В этом письме нет вложений."
        else:
            answer = f"{row.sender}:\n{row.body[:1200] if 'подробнее' in q else summary}"
        return say(answer, [{"id": row.id, "subject": row.subject, "text": row.sender}])

    result = ask(db, owner, account, question)
    hits = result["sources"]
    if hits:
        result["reply"] = f"{result['title']} · {len(hits)}" + (
            " (первые 10)" if len(hits) == 10 else ""
        )
    elif result["title"] == "Прочитанные вложения":
        result["reply"] = (
            "Ничего не нашёл. Для поиска по содержимому сначала прочитайте вложение в письме."
        )
    elif result["title"].startswith("Поиск"):
        result["reply"] = (
            "Совпадений нет. Попробуйте «Найди» и слово из письма или спросите «Что требует ответа?»."
        )
    else:
        result["reply"] = f"{result['title']}: ничего не найдено."
    return result


def ask(db, owner, account, question):
    q = question.strip().casefold()
    stmt = (
        select(m)
        .join(accounts)
        .where(
            accounts.c.owner == owner,
            m.c.account == account,
            m.c.folder.in_(["INBOX", "SENT", "ARCHIVE"]),
        )
    )
    attachment = re.match(
        r"^(?:найди )?(?:во вложениях|вложение|вложения|файлы|files)[: ]*(.*)$", q
    )
    if attachment:
        needle = attachment[1].strip()
        stmt = (
            select(m.c.id, m.c.files, documents.c.part, documents.c.text)
            .select_from(m.join(accounts).join(documents))
            .where(
                accounts.c.owner == owner,
                m.c.account == account,
                m.c.folder.in_(["INBOX", "SENT", "ARCHIVE"]),
            )
            .order_by(m.c.received.desc(), documents.c.part)
        )
        hits = []
        for row in db.execute(stmt):
            name = row.files[row.part]
            pos = row.text.casefold().find(needle)
            if pos < 0 and needle not in name.casefold():
                continue
            start = max(0, pos - 80)
            hits.append(
                {
                    "id": row.id,
                    "part": row.part,
                    "subject": name,
                    "text": row.text[start : start + 240],
                }
            )
            if len(hits) >= 10:
                break
        return {"title": "Прочитанные вложения", "sources": hits}
    if re.search(r"памят|обещал|обязательств|договорённост|договоренност|запомни|commitment", q):
        hits = []
        for r in db.execute(entries(owner, account)):
            if r.state != "active":
                continue
            if "обещал" in q and r.kind != "mine":
                continue
            if "обязательств" in q and r.kind == "fact":
                continue
            label = {"mine": "Я", "theirs": "Другие", "fact": "Факт"}[r.kind]
            due = " · " + r.due if r.due else ""
            hits.append(
                {
                    "id": r.message,
                    "part": r.part,
                    "key": r.id,
                    "subject": r.subject,
                    "text": f"{label}: {r.note}{due} — «{r.quote}»",
                }
            )
            if len(hits) >= 10:
                break
        return {"title": "Подтверждённая память", "sources": hits}
    if re.search(r"непрочитан|новые письма|unread", q):
        title = "Непрочитанные письма"
        stmt = stmt.where(m.c.unread == 1, m.c.folder == "INBOX")

        def select_text(r):
            return r.analysis["summary"] or r.sender
    elif "ответ" in q or "reply" in q:
        title = "Требуют ответа"

        def select_text(r):
            return r.analysis["summary"] if r.analysis["reply"] else None
    elif re.search("поруч|задач|task", q):
        title = "Открытые поручения"

        def select_text(r):
            return (
                f"{r.task}: {r.analysis['task']}" if r.task in ("принято", "предложено") else None
            )
    elif re.search("недел|сегодня|сводк|digest|today|week", q):
        stmt = stmt.where(m.c.folder == "INBOX")
        now = datetime.now(UTC)
        week = bool(re.search("недел|week", q))
        since = (
            now - timedelta(days=7)
            if week
            else now.replace(hour=0, minute=0, second=0, microsecond=0)
        )
        stmt = stmt.where(
            m.c.received >= int(since.timestamp()), m.c.received <= int(now.timestamp())
        )
        title = "Последние семь дней" if week else "Сегодня · UTC"

        def select_text(r):
            if "важн" in q and not r.analysis["important"]:
                return None
            return r.analysis["summary"] or r.subject
    else:
        needle = re.sub(r"^(найди|поиск|find|search)[: ]+", "", q).strip()
        title = "Поиск по письмам и названиям файлов"

        def select_text(r):
            content = "\n".join([r.subject, r.sender, r.recipients, r.body, *r.files])
            return (
                (r.analysis["summary"] or r.subject)
                if needle and needle in content.casefold()
                else None
            )

    results = []
    for row in db.execute(stmt.order_by(m.c.received.desc())):
        value = select_text(row)
        if value:
            results.append({"id": row.id, "subject": row.subject, "text": value})
        if len(results) == 10:
            break
    return {"title": title, "sources": results}
