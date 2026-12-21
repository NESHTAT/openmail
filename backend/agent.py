"""Read-only local tools. Only the authenticated user's question selects a tool."""

import re
from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import select

from .db import accounts, documents, memory, projects, visible_folder, visible_unread
from .db import messages as m
from .followups import correspondents, inferred_cards, reminder_draft, report, scan, sent_hint
from .memory import entries
from .search import AMOUNT, project_matches, waiting_days


def suggested_reply(row):
    prefs = row.pixel or {}
    people = correspondents(row.recipients if row.folder == "SENT" else row.sender)
    contact, name = next(iter(people.items())) if len(people) == 1 else ("", "")
    tones = {v["contact"]: v["tone"] for v in prefs.get("contacts", [])}
    tone = tones.get(contact, prefs.get("tone", "Деловой"))
    if tone == "Кратко":
        return "Спасибо! Какие детали важно учесть?"
    greeting, body = {
        "Деловой": (
            "Здравствуйте",
            f"Спасибо за письмо «{row.subject}». Подскажите, пожалуйста, какие детали важно учесть?",
        ),
        "Дружелюбный": (
            "Привет",
            f"Спасибо за письмо про «{row.subject}»! Что сейчас важнее всего?",
        ),
        "Официальный": (
            "Добрый день",
            f"Благодарю за информацию по теме «{row.subject}». Прошу уточнить детали.",
        ),
    }[tone]
    if name and prefs.get("by_name", True):
        greeting += ", " + name.split()[0]
    return f"{greeting}! {body}"


def weekly_review(db, owner, account, offset, minutes=0):
    now = datetime.now(timezone(timedelta(minutes=minutes)))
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
        .where(accounts.c.owner == owner, m.c.account == account, visible_folder == "INBOX", recent)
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
    candidates = inferred_cards(sent, now.tzinfo)
    cards.extend(candidates)
    reply = (
        f"За 7 дней проверено писем: {scanned} входящих, {len(sent)} отправленных.\n"
        f"Открытых обязательств: {promises}, из них просрочено: {overdue}.\n"
        f"Отдельных просьб: {requests}.\n\n"
        "Учитываю подтверждённые обязательства по этим письмам и все прежние просрочки по местному времени. "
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


def monthly_review(db, owner, account, question, offset, minutes):
    now = datetime.now(timezone(timedelta(minutes=minutes)))
    start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=29)
    # Resolve replies against the whole period before narrowing to a topic:
    # an answer in the same thread need not repeat the search term.
    term = (
        re.search(r'[«„"]([^»“"]+)[»“"]', question)
        or re.search(r"([\w.+-]+@[\w.-]+\.\w+)", question)
        or re.search(r"(?:месяц(?:а)?|30 дней|тридцать дней)\s*:\s*([^?!\n]+)", question)
        or re.search(
            r"\bс (?:компанией|поставщиком)\s+(?!за\b)([^,.?!]+?)(?:\s+за\b|[,.?!]|$)", question
        )
    )
    needle = term[1].strip() if term else ""
    supplier = not needle and "поставщик" in question
    rows, notes = scan(
        db,
        owner,
        account,
        period=(int(start.timestamp()), int(now.timestamp())),
        search_body=bool(needle or supplier),
    )
    scope = "Чтобы уточнить поиск, укажите компанию в кавычках или адрес почты."
    if needle or supplier:
        scope = (
            f"Фильтр: «{needle}»."
            if needle
            else "Поставщики: поиск по словам «поставщик», «поставка», «отгрузка», «закупка» и их формам."
        )

        def matches(row):
            text = "\n".join(
                row[k] or "" for k in ("subject", "sender", "recipients", "body")
            ).casefold()
            return (
                needle in text
                if needle
                else re.search(r"\b(?:поставщик|поставк|поставок|отгрузк|закупк)\w*", text)
            )

        rows = [r for r in rows if matches(r)]
    heading = f"Разбор за 30 дней · {start:%d.%m.%Y} — {now:%d.%m.%Y}"
    return review_result(db, owner, account, rows, notes, now, offset, heading, scope)


DOCUMENT = re.compile(
    r"\b(?:сч[её]т(?:а|у|ом|ов)?|договор(?:а|у|ом|ов)?|инвойс|invoice|contract)\b", re.I
)


def project_report(db, owner, account, project, offset, minutes):
    rows, notes = scan(db, owner, account, search_body=True)
    selected = [row for row in rows if project_matches(row, project.terms)]
    now = datetime.now(timezone(timedelta(minutes=minutes)))
    return review_result(
        db,
        owner,
        account,
        selected,
        notes,
        now,
        offset,
        f"Проект «{project.name}»",
        "По всей загруженной переписке ящика.",
        detailed=True,
    )


def contact_report(db, owner, account, contacts, offset, minutes):
    rows, notes = scan(db, owner, account, search_body=True)
    chosen = set(contacts)
    selected = []
    for row in rows:
        if not chosen.intersection(row["contacts"]):
            continue
        if pending := row.get("pending_contacts"):
            waiting = chosen.intersection(pending)
            if waiting:
                row["analysis"]["waitingFor"] = ", ".join(sorted(waiting))
            else:
                row["analysis"].pop("waiting", None)
        selected.append(row)
    now = datetime.now(timezone(timedelta(minutes=minutes)))
    scope = "Нет переписки с выбранными контактами."
    if selected:
        latest = selected[0]
        scope = (
            f"Последнее письмо: {latest['subject'] or 'Без темы'}\n{latest['analysis']['summary']}"
        )
    return review_result(
        db,
        owner,
        account,
        selected,
        notes,
        now,
        offset,
        "Контакты · " + ", ".join(sorted(chosen)),
        scope,
        detailed=True,
    )


def project_details(db, owner, account, rows, now):
    """Keep verbatim evidence separate from confirmed facts. Never add amounts together."""
    evidence, timeline = [], []
    selected = {r["id"]: r for r in rows}

    def extract(row, text, part=None):
        hits = list(dict.fromkeys(match[0] for match in AMOUNT.finditer(text)))
        marker = DOCUMENT.search(text)
        if not hits and not marker:
            return
        pos = (marker or AMOUNT.search(text)).start()
        excerpt = text[max(0, pos - 45) : pos + 110]
        evidence.append(
            dict(
                id=row["id"],
                part=part,
                key=f"evidence:{row['id']}:{part}",
                subject=row["files"][part] if part is not None else row["subject"],
                label="Суммы · проверьте" if hits else "Счёт или договор · проверьте",
                text=(", ".join(hits[:5]) + "\n" if hits else "") + excerpt,
            )
        )

    for row in rows:
        extract(row, "\n".join([row["subject"], row["body"]]))
        for part, name in enumerate(row["files"]):
            evidence.append(
                dict(
                    id=row["id"],
                    part=part,
                    key=f"file:{row['id']}:{part}",
                    subject=name,
                    label="Вложение",
                    text=row["subject"],
                )
            )
        when = (
            datetime.fromtimestamp(row["received"], now.tzinfo).strftime("%d.%m.%Y")
            if row["received"]
            else "Без даты"
        )
        peer = "Кому: " + row["recipients"] if row["folder"] == "SENT" else row["sender"]
        timeline.append(
            dict(
                id=row["id"],
                key="timeline:" + row["id"],
                subject=row["subject"],
                label=f"Хронология · {when}",
                text=f"{peer}\n{row['analysis']['summary']}",
            )
        )
    if selected:
        stmt = (
            select(documents.c.message, documents.c.part, documents.c.text)
            .select_from(documents.join(m).join(accounts))
            .where(
                accounts.c.owner == owner,
                m.c.account == account,
                visible_folder.in_(["INBOX", "ARCHIVE", "SENT"]),
            )
            .order_by(documents.c.message, documents.c.part)
        )
        for doc in db.execute(stmt):
            if doc.message in selected:
                extract(selected[doc.message], doc.text, doc.part)
    return evidence + timeline


def review_result(db, owner, account, rows, notes, now, offset, heading, scope, *, detailed=False):
    today = now.date().isoformat()
    selected = {r["id"]: r for r in rows}
    active = [n for n in notes if n.message in selected and n.state == "active"]
    cards = []

    def peer(row):
        return row["recipients"] if row["folder"] == "SENT" else row["sender"]

    def draft(row, fallback):
        return dict(draft=row["draft"] or fallback, saved=bool(row["draft"]))

    for n in active:
        row = selected[n.message]
        late = bool(n.due and n.due < today)
        label = {"mine": "Мы обещали", "theirs": "Нам обещали", "fact": "Подтверждённый факт"}[
            n.kind
        ]
        if n.due:
            status = "Просрочено" if late else "Срок сегодня" if n.due == today else "Срок"
            label = f"{status} · {n.due} · {label}"
        card = dict(
            id=n.message,
            key=n.id,
            part=n.part,
            subject=n.subject,
            label=label,
            late=late,
            text=f"{peer(row)}\n{n.note}\n«{n.quote}»",
        )
        if n.kind == "theirs":
            card.update(
                draft(
                    row,
                    f"Здравствуйте! Подскажите, пожалуйста, как продвигается работа по договорённости «{n.note}»? Когда ждать результат?",
                )
            )
        elif n.kind == "mine":
            answer = f"Здравствуйте! Возвращаюсь к договорённости «{n.note}». " + (
                "Первоначальный срок прошёл. Подскажите, пожалуйста, какой новый срок вам подойдёт?"
                if late
                else "Подскажите, пожалуйста, изменились ли ваши требования к результату?"
            )
            card.update(draft(row, answer))
        cards.append(card)
    needs = [r for r in rows if r["folder"] == "INBOX" and r["analysis"]["reply"]]
    waiting = [r for r in rows if r["analysis"].get("waiting")]
    for row in needs + waiting:
        analysis = row["analysis"]
        outgoing = row["folder"] == "SENT"
        detail = analysis["waiting"] if outgoing else analysis["summary"]
        proposal = (
            reminder_draft(detail, row["draft"])
            if outgoing
            else draft(row, suggestion(row["subject"], False))
        )
        cards.append(
            dict(
                id=row["id"],
                key="reply:" + row["id"],
                subject=row["subject"],
                label="Жду ответа" if outgoing else "Ждут вашего ответа",
                text=f"{analysis.get('waitingFor') or peer(row)}\n{detail}",
                **proposal,
            )
        )
    possible = inferred_cards([r for r in rows if r["folder"] == "SENT"], now.tzinfo)
    cards.extend(possible)
    summary = [
        heading,
        scope,
        f"Загруженных писем в выборке: {len(rows)}.",
        f"Открытые обязательства · Мы обещали: {sum(n.kind == 'mine' for n in active)}. Нам обещали: {sum(n.kind == 'theirs' for n in active)}.",
        f"Просрочено: {sum(bool(n.due and n.due < today) for n in active)}. Срок сегодня: {sum(n.due == today for n in active)}.",
        f"Ждут вашего ответа: {len(needs)}. Вы ждёте ответа: {len(waiting)}.",
        f"Возможных обещаний для проверки: {len(possible)}.",
    ]
    window = db.scalar(
        select(accounts.c.days).where(
            accounts.c.owner == owner, accounts.c.id == account, accounts.c.host != ""
        )
    )
    if detailed:
        tasks = [r for r in rows if r["task"] in ("принято", "предложено")]
        summary.insert(
            3,
            f"Вложений: {sum(len(r['files']) for r in rows)}. Открытых задач: {len(tasks)}. Подтверждённых фактов: {sum(n.kind == 'fact' for n in active)}.",
        )
        for row in tasks:
            cards.append(
                dict(
                    id=row["id"],
                    key="task:" + row["id"],
                    subject=row["subject"],
                    label="Задача · " + row["task"],
                    text=row["analysis"]["task"],
                )
            )
        cards.extend(project_details(db, owner, account, rows, now))
    elif window and window < 30:
        summary.append(f"Окно синхронизации: {window} дн. Переписка за месяц может быть неполной.")
    reply = "\n".join(summary) + sent_hint(db, owner, account)
    return dict(reply=reply, sources=cards[offset : offset + 10], total=len(cards))


def project_name(question):
    q = question.casefold()
    return re.search(r'\bпроект(?:у|а|е)?\s*:?\s*[«„"]([^»“"]+)[»“"]', q)


def mailbox_report(db, owner, account, question, offset, timezone_minutes):
    q = question.strip().casefold().rstrip("?!., ")
    days = waiting_days(q)
    if (
        days is None
        and re.search(r"\b(?:месяц|разбор месяца|итоги месяца|30 дней|тридцать дней)\b", q)
        and re.search(
            r"разбор|разбери|договор[её]нност|обеща|обязательств|просроч|сводк|итоги|черновик|без ответа|ответить",
            q,
        )
    ):
        return monthly_review(db, owner, account, q, offset, timezone_minutes)
    match = project_name(q)
    if match:
        options = db.execute(
            select(projects)
            .join(accounts)
            .where(accounts.c.owner == owner, projects.c.account == account)
        )
        found = [p for p in options if p.name.casefold() == match[1].strip()]
        if len(found) == 1:
            return project_report(db, owner, account, found[0], offset, timezone_minutes)
        return dict(
            reply="Откройте нужный проект в разделе «Проекты» и нажмите «Сводка Пикселя»."
            if found
            else "В этом ящике нет проекта с таким названием. Создайте его в разделе «Проекты».",
            sources=[],
        )
    if "поставщик" in q and re.search(r"не ответил|без ответа|жду ответа", q):
        return report(
            db, owner, account, "waiting", offset, timezone_minutes, suppliers=True, days=days
        )
    if "без ответа" in q and not re.search(r"исходящ|отправлен|входящ|кому|кто", q):
        return report(db, owner, account, "both", offset, timezone_minutes, days=days)
    if "без ответа" in q and "входящ" in q:
        return report(db, owner, account, "needs", offset, timezone_minutes, days=days)
    if re.search(
        r"кто (?:мне )?(?:ещ[её] |до сих пор )?не ответил|от кого (?:я )?жду|жду ответа|(?:исходящ|отправлен).*без ответа|мне не ответил",
        q,
    ):
        return report(db, owner, account, "waiting", offset, timezone_minutes, days=days)
    if re.search(
        r"кому (?:я )?(?:ещ[её] )?не ответил|кому (?:мне )?(?:надо |нужно |пора )?ответить|что требует ответа|жд(?:ут|[её]т) (?:моего )?ответа",
        q,
    ):
        return report(db, owner, account, "needs", offset, timezone_minutes, days=days)
    if re.search(r"недел|(?:7|семь) дней", q) and re.search(
        r"разбор|разбери|обещан|обещал|обязательств|просроч|подготовь ответ|черновик", q
    ):
        return weekly_review(db, owner, account, offset, timezone_minutes)
    if re.fullmatch(
        r"(?:пиксель[, ]+)?(?:что (?:мне )?(?:нужно |надо )?сделать сегодня|"
        r"(?:мои )?(?:приоритеты|дела|план) на сегодня|что требует моего внимания)",
        q,
    ) or (
        re.search(r"сводк|дайджест|итоги дня|что (?:нового )?сегодня|daily digest", q)
        and not re.search(r"недел|7 дней", q)
    ):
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
            select(m, accounts.c.pixel)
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
            answer = row.draft or "Вариант ответа:\n" + suggested_reply(row)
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
            visible_folder.in_(["INBOX", "SENT", "ARCHIVE"]),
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
                visible_folder.in_(["INBOX", "SENT", "ARCHIVE"]),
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
        stmt = stmt.where(visible_unread == 1, visible_folder == "INBOX")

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
        stmt = stmt.where(visible_folder == "INBOX")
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
