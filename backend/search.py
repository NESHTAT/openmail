"""Local, source-level search of a single mailbox."""

import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import func, select

from .db import accounts, documents, projects, visible_folder
from .db import messages as m

KINDS = {
    "invoice": re.compile(
        r"(?<![^\W_])(?:сч[её]т(?:а|у|ом|ов|ы)?|инвойс\w*|invoice)(?![^\W_])", re.I
    ),
    "contract": re.compile(
        r"(?<![^\W_])(?:договор(?:а|у|ом|ов|ы|е)?|контракт(?:а|у|ом|ов|ы)?|contract)(?![^\W_])",
        re.I,
    ),
}
NUMBER = r"\d{1,12}(?:[ \u00a0\u202f]\d{3}){0,3}(?:[.,]\d{1,2})?"
UNIT = r"₽|€|\$|руб(?:лей|ля|ль)?\b|RUB\b|USD\b|EUR\b|евро\b|доллар(?:ов|а)?\b"
AMOUNT = re.compile(rf"(?<![\w.,−-])({NUMBER})[ \u00a0\u202f]{{0,3}}({UNIT})", re.I)
MONTHS = "январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь".split()
MONTH_NAMES = (
    "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
)
CALENDAR_DATE = (
    rf"\d{{1,2}}(?:\.\d{{1,2}}(?:\.\d+)?|\s+(?:{'|'.join(MONTH_NAMES)})(?:\s+\d{{4}})?)"
    r"\b(?!\.\d)"
)
DATE_QUERY = re.compile(
    rf"\b(?:с\s+(?P<start>{CALENDAR_DATE}|\d{{1,2}})\s+по|за)\s+(?P<end>{CALENDAR_DATE})"
)


class InvalidSearchDate(ValueError):
    pass


def calendar_period(q, today):
    match = DATE_QUERY.search(q)
    if not match:
        if re.search(rf"\bс\s+(?:{CALENDAR_DATE}|\d{{1,2}})\s+по\s+\d", q):
            raise InvalidSearchDate
        return None

    def parts(text):
        day, month, *year = text.replace(".", " ").split()
        number = int(month) if month.isdigit() else MONTH_NAMES.index(month) + 1
        return int(day), number, int(year[0]) if year else None

    def checked(year, month, day):
        if not 1900 <= year <= 2099:
            raise InvalidSearchDate
        try:
            return date(year, month, day)
        except ValueError as exc:
            raise InvalidSearchDate from exc

    day, month, year = parts(match["end"])
    start = match["start"]
    first = parts(start) if start and not start.isdigit() else None
    end_year = year if year is not None else today.year - (month > today.month)
    if year is None and first and first[2] is not None:
        end_year = first[2] + (first[1] > month)
    end = checked(end_year, month, day)
    if not start:
        return end, end
    if not first:
        return checked(end_year, month, int(start)), end
    day, start_month, start_year = first
    if start_year is None:
        start_year = end_year - (start_month > month)
    return checked(start_year, start_month, day), end


class Filters(BaseModel, extra="forbid"):
    text: str = Field("", max_length=200)
    sender: str = Field("", max_length=200)
    kind: Literal["all", "invoice", "contract", "file", "mail"] = "all"
    start: date | None = None
    end: date | None = None
    project: str | None = Field(None, max_length=64)
    amount: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2)
    comparison: Literal["gt", "gte", "lt", "lte", "eq"] = "gte"
    amount_max: Decimal | None = Field(None, ge=0, max_digits=18, decimal_places=2)
    currency: Literal["RUB", "USD", "EUR"] = "RUB"
    latest: bool = False


class DocumentQuery(Filters):
    """Chat-only attachment scope; the manual filter contract stays unchanged."""

    context: str | None = None


def money(number):
    return Decimal("".join(number.split()).replace(",", "."))


def currency(unit):
    if unit.lower().startswith(("usd", "$", "доллар")):
        return "USD"
    if unit.lower() in ("€", "eur", "евро"):
        return "EUR"
    return "RUB"


class InvalidSearchAmount(ValueError):
    pass


COMPARISONS = {
    "не больше": "lte",
    "не более": "lte",
    "не выше": "lte",
    "не дороже": "lte",
    "до": "lte",
    "не меньше": "gte",
    "не менее": "gte",
    "не ниже": "gte",
    "не дешевле": "gte",
    "от": "gte",
    "на сумму": "eq",
    "ровно": "eq",
    "меньше": "lt",
    "дешевле": "lt",
    "ниже": "lt",
    "больше": "gt",
    "выше": "gt",
    "дороже": "gt",
    "свыше": "gt",
}
PRICE = rf"({NUMBER})(?:\s*({UNIT}))?(?!\w|[.,]\d|\s+\d)"
PRICE_RANGE = re.compile(rf"\bот\s+{PRICE}\s+до\s+{PRICE}", re.I)
OPERATORS = "|".join(COMPARISONS).replace(" ", r"\s+")
PRICE_LIMIT = re.compile(rf"\b({OPERATORS})\s+{PRICE}", re.I)


def extract_price(q, filters):
    # Keep offsets intact and never interpret a quoted phrase as a filter.
    plain = re.sub(r'[«"„][^»"“]+[»"“]', lambda m: "_" * len(m[0]), q)
    if re.search(
        rf"\b(?:от|до)\s+\d{{1,2}}(?:\.\d{{1,2}}\.\d{{4}}|\s+(?:{'|'.join(MONTH_NAMES)}))\b", plain
    ):
        raise InvalidSearchDate
    span = PRICE_RANGE.search(plain)
    match = span or PRICE_LIMIT.search(plain)
    if not match:
        return q
    # Never silently interpret a different currency or a multiplier as rubles.
    if re.match(r"\s*(?:[a-z]{3}\b|тыс\w*|млн\w*|млрд\w*|миллион\w*|£|¥)", plain[match.end() :]):
        raise InvalidSearchAmount
    if not span and re.match(r"\s+до\s+", plain[match.end() :]):
        raise InvalidSearchAmount
    if span:
        low, unit, high, upper_unit = span.groups()
        if unit and upper_unit and currency(unit) != currency(upper_unit):
            raise InvalidSearchAmount
        filters.amount = money(low)
        filters.amount_max = money(high)
        filters.currency = currency(unit or upper_unit or "RUB")
        if filters.amount > filters.amount_max:
            raise InvalidSearchAmount
    else:
        operator, value, unit = match.groups()
        filters.amount = money(value)
        filters.comparison = COMPARISONS[" ".join(operator.split())]
        filters.currency = currency(unit or "RUB")
    return q[: match.start()] + q[match.end() :]


def project_matches(row, terms):
    text = "\n".join(
        [row["subject"], row["sender"], row["recipients"], *row["files"], row["body"]]
    ).lower()
    return any(term in text for term in terms)


def period(q, today):
    if exact := calendar_period(q, today):
        return exact
    if "прошл" in q and "недел" in q:
        monday = today - timedelta(days=today.weekday())
        return monday - timedelta(days=7), monday - timedelta(days=1)
    if "недел" in q or "7 дней" in q:
        return today - timedelta(days=6), today
    if "прошлый месяц" in q:
        end = today.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if "этот месяц" in q:
        return today.replace(day=1), today
    if "месяц" in q or "30 дней" in q:
        return today - timedelta(days=29), today
    if "вчера" in q:
        return (today - timedelta(days=1),) * 2
    if "сегодня" in q:
        return today, today
    match = re.search(r"\bза (" + "|".join(MONTHS) + r")\b(?: (19\d\d|20\d\d))?", q)
    if match:
        month = MONTHS.index(match[1]) + 1
        start = date(int(match[2]) if match[2] else today.year - int(month > today.month), month, 1)
        return start, (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return None, None


def waiting_days(question):
    if not re.search(r"без ответа|не ответил|жду ответа|жд[ёеу]т (?:моего )?ответа", question):
        return None
    match = re.search(
        r"\b(?:дольше|больше|более|свыше)\s+(?:недели|([1-9]\d{0,3})\s+(?:дня|дней|суток))\b",
        question,
    )
    if match:
        return int(match[1]) if match[1] else 7


def parse(question, today):
    q = question.casefold().strip().rstrip(".?!")
    if not re.match(r"^(?:пиксель,? )?(?:найди|покажи|отыщи|поищи)\b", q):
        return None
    project = re.search(r'\bпроект[уае]?\s*[«"„]([^»"“]+)[»"“]', q)
    if project:
        q = q[: project.start()] + q[project.end() :]
    plain = re.sub(r'[«"„][^»"“]+[»"“]', lambda match: " " * len(match[0]), q)
    if waiting_days(plain) is not None:
        return None
    kind = next((key for key, pattern in KINDS.items() if pattern.search(plain)), None)
    contextual = re.search(r"\b(?:в переписке|из переписки)\b", plain)
    if not kind:
        if re.search(r"\bдокумент(?:ы|ов)?\b", plain) or (
            contextual and re.search(r"\b(?:вложения|файлы|вложение|файл)\b", plain)
        ):
            kind = "file"
        elif re.search(r"\b(?:письма|письмо|писем)\b", plain):
            kind = "mail"
        else:
            return None
    start, end = period(plain, today)
    scope = re.search(r"\bво вложениях\b", plain)
    files_only = kind != "mail" and (contextual or scope)
    query_type = DocumentQuery if files_only else Filters
    filters = query_type(
        kind=kind,
        start=start,
        end=end,
        latest=bool(re.search(r"\bпоследн(?:ий|юю|ее)\b(?! месяц)", plain)),
    )
    if contextual and isinstance(filters, DocumentQuery):
        match = re.match(r'\s*[«"„]([^»"“]+)[»"“]', q[contextual.end() :])
        filters.context = match[1].strip() if match else ""
        if match:
            q = q[: contextual.start()] + q[contextual.end() + match.end() :]
    if scope and files_only:
        # Do not let "от Иванова во вложениях" extend the sender filter.
        unquoted = re.sub(r'[«"„][^»"“]+[»"“]', lambda match: " " * len(match[0]), q)
        if marker := re.search(r"\bво вложениях\b", unquoted):
            q = q[: marker.start()] + q[marker.end() :]
    q = extract_price(q, filters)
    sender = re.search(
        r'\bот\s+(?:[«"„]([^»"“]+)[»"“]|(.+?)(?= (?:за |с |по |на |больше|меньше|дороже|сегодня|вчера|от )|$))',
        q,
    )
    if sender and not re.match(r"\d", sender[1] or sender[2]):
        filters.sender = (sender[1] or sender[2]).strip()
        q = q[: sender.start()] + q[sender.end() :]
    term = re.search(r'[«"„]([^»"“]+)[»"“]', q)
    if term:
        filters.text = term[1]
        q = q[: term.start()] + q[term.end() :]
    elif (
        kind == "mail"
        and filters.amount is None
        and not (filters.sender or filters.start or project or filters.latest)
    ):
        return None
    return filters, project[1].strip() if project else None


def excerpt(text, filters):
    pos = 0
    if filters.kind in KINDS:
        marker = KINDS[filters.kind].search(text)
        if not marker:
            return None
        pos = marker.start()
    if filters.text:
        pos = text.casefold().find(filters.text.casefold())
        if pos < 0:
            return None
    if filters.amount is not None:
        for match in AMOUNT.finditer(text):
            if currency(match[2]) != filters.currency:
                continue
            n = money(match[1])
            if filters.amount_max is not None and n > filters.amount_max:
                continue
            target = filters.amount
            if {
                "gt": n > target,
                "gte": n >= target,
                "lt": n < target,
                "lte": n <= target,
                "eq": n == target,
            }[filters.comparison]:
                pos = match.start()
                break
        else:
            return None
    return text[max(0, pos - 60) : pos + 130].strip()


def thread_context(db, owner, account, needle, terms):
    """Newest matching subject or body per nonempty thread in this mailbox."""
    stmt = (
        select(m.c.thread, m.c.id, m.c.subject, m.c.body)
        .join(accounts)
        .where(
            accounts.c.owner == owner,
            m.c.account == account,
            visible_folder.in_(["INBOX", "ARCHIVE", "SENT"]),
            m.c.thread != "",
        )
        .order_by(m.c.received.desc(), m.c.id)
        .execution_options(yield_per=25)
    )
    if terms:
        stmt = stmt.add_columns(m.c.sender, m.c.recipients, m.c.files)
    result = {}
    for row in db.execute(stmt).mappings():
        if not row["thread"].strip() or row["thread"] in result:
            continue
        if terms and not project_matches(row, terms):
            continue
        for text in (row["subject"], row["body"]):
            folded = text.casefold()
            pos = folded.find(needle)
            if pos < 0:
                continue
            # Case folding can expand a character, e.g. ß -> ss.
            if len(folded) != len(text):
                offset = 0
                for index, char in enumerate(text):
                    offset += len(char.casefold())
                    if offset > pos:
                        pos = index
                        break
            start = max(0, pos - 40)
            result[row["thread"]] = (row["id"], text[start : start + 240].strip())
            break
    return result


def search(db, owner, account, filters, offset, minutes, project_name=None):
    tz = timezone(timedelta(minutes=minutes))

    def empty(reason):
        return dict(reply=reason, sources=[], total=0, localReport=True)

    terms = None
    labels = [
        {
            "all": "Письма и вложения",
            "file": "Вложения",
            "mail": "Письма",
            "invoice": "Счета",
            "contract": "Договоры",
        }[filters.kind]
    ]
    contexts = None
    files_only = isinstance(filters, DocumentQuery)
    if files_only and filters.kind != "file":
        labels.append("только вложения")
    if files_only and filters.context is not None:
        if not 1 <= len(filters.context) <= 200:
            return empty(
                "Укажите фразу из переписки в кавычках, например: Найди договоры в переписке «Орбита»."
            )
        labels.append(f"переписка «{filters.context}»")
    if filters.project is not None or project_name is not None:
        options = db.execute(
            select(projects)
            .join(accounts)
            .where(accounts.c.owner == owner, projects.c.account == account)
        )
        found = [
            p
            for p in options
            if (
                p.id == filters.project
                if project_name is None
                else p.name.casefold() == project_name
            )
        ]
        if len(found) != 1:
            return empty("Уточните проект в разделе «Умный поиск».")
        terms = found[0].terms
        labels.append("проект «" + found[0].name + "»")
    if filters.start and filters.end and filters.start > filters.end:
        return empty("Начальная дата позже конечной.")
    if filters.amount_max is not None and (
        filters.amount is None or filters.comparison != "gte" or filters.amount > filters.amount_max
    ):
        return empty("Проверьте границы суммы.")
    if files_only and filters.context:
        contexts = thread_context(db, owner, account, filters.context, terms)
        if not contexts:
            return empty(" · ".join(labels) + "\nНет подходящих цепочек в загруженной почте.")
    stmt = (
        select(
            m.c.id,
            visible_folder.label("folder"),
            m.c.subject,
            m.c.sender,
            m.c.recipients,
            m.c.received,
            m.c.files,
        )
        .join(accounts)
        .where(
            accounts.c.owner == owner,
            m.c.account == account,
            visible_folder.in_(["INBOX", "ARCHIVE", "SENT"]),
        )
    )
    if contexts is not None:
        stmt = stmt.add_columns(m.c.thread)
    if not files_only or terms:
        stmt = stmt.add_columns(m.c.body)
    if files_only and db.dialect.name == "sqlite":
        stmt = stmt.where(func.json_array_length(m.c.files) > 0)
    if filters.start:
        stmt = stmt.where(m.c.received >= datetime.combine(filters.start, time.min, tz).timestamp())
        labels.append(f"с {filters.start:%d.%m.%Y}")
    if filters.end:
        stmt = stmt.where(
            m.c.received < datetime.combine(filters.end, time.min, tz).timestamp() + 86400
        )
        labels.append(f"по {filters.end:%d.%m.%Y}")
    if filters.sender:
        labels.append("от " + filters.sender)
    if filters.text:
        labels.append("«" + filters.text + "»")
        if db.dialect.name == "sqlite" and filters.kind != "file" and not files_only:
            # SQLite lower() is ASCII-only. Preserve excerpt's Unicode and newline semantics.
            combined = m.c.subject + "\n" + m.c.body
            candidate = func.instr(func.om_fold(combined), filters.text.casefold()) > 0
            if filters.kind != "mail":
                candidate |= func.json_array_length(m.c.files) > 0
            stmt = stmt.where(candidate)
    if filters.amount_max is not None:
        labels.append(f"от {filters.amount} до {filters.amount_max} {filters.currency}")
    elif filters.amount is not None:
        sign = {"gte": "≥", "gt": ">", "lt": "<", "lte": "≤", "eq": "="}[filters.comparison]
        labels.append(f"{sign} {filters.amount} {filters.currency}")
    hits = []
    total = 0
    rows = db.execute(
        stmt.order_by(m.c.received.desc(), m.c.id).execution_options(yield_per=25)
    ).mappings()
    for batch in rows.partitions(25):
        selected = [
            r
            for r in batch
            if (contexts is None or r["thread"] in contexts)
            and filters.sender.casefold() in r["sender"].casefold()
            and (not terms or project_matches(r, terms))
        ]
        ids = [r["id"] for r in selected if r["files"]]
        texts = {}
        if (
            ids
            and filters.kind != "mail"
            and (filters.text or filters.amount is not None or filters.kind in KINDS)
        ):
            docs = select(documents.c.message, documents.c.part, documents.c.text).where(
                documents.c.message.in_(ids)
            )
            texts = {
                (d.message, d.part): d.text
                for d in db.execute(docs.execution_options(yield_per=10))
            }
        for r in selected:
            sources = []
            if filters.kind != "file" and not files_only:
                sources.append((None, r["subject"], r["body"]))
            if filters.kind != "mail":
                sources.extend(
                    (i, name, texts.get((r["id"], i), "")) for i, name in enumerate(r["files"])
                )
            for part, title, body in sources:
                snippet = excerpt(title + "\n" + body, filters)
                if snippet is None:
                    continue
                if offset <= total < offset + 10:
                    day = (
                        datetime.fromtimestamp(r["received"], tz).strftime("%d.%m.%Y")
                        if r["received"]
                        else "Без даты"
                    )
                    peer = "Кому: " + r["recipients"] if r["folder"] == "SENT" else r["sender"]
                    if contexts is not None:
                        mid, evidence = contexts[r["thread"]]
                        origin = "В этом письме" if mid == r["id"] else "В другом письме цепочки"
                        snippet += f"\n{origin}: «{evidence}»"
                    hits.append(
                        dict(
                            id=r["id"],
                            subject=title,
                            part=part,
                            label=f"{day} · {peer}",
                            text=snippet,
                        )
                    )
                total += 1
                if filters.latest:
                    break
            if filters.latest and total:
                break
        if filters.latest and total:
            break
    if filters.latest:
        labels.append("последнее совпадение по дате письма")
    reply = " · ".join(labels) + f"\nНайдено: {total}."
    if contexts and (filters.start or filters.end or filters.sender):
        reply += " Даты и отправитель относятся к письму с файлом, контекст — ко всей цепочке."
    if filters.kind != "mail":
        reply += " Поиск внутри файлов — только по уже прочитанным вложениям."
    if filters.amount is not None:
        reply += " Сверьте сумму с источником: она может относиться к другой позиции."
    return dict(reply=reply, sources=hits, total=total, localReport=True)
