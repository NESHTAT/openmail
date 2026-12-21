"""Optional date hints for verbatim promises, never persisted deadlines."""

import re
from datetime import date, datetime, timedelta, tzinfo

from .intelligence import quote_spans

_NUMBERS = {word: n for n, word in enumerate("один два три четыре пять шесть семь".split(), 1)}
_TERM = re.compile(
    r"(?<!\w)(?:"
    r"(?P<absolute>[0-9]{1,4}[./-][0-9]{1,2}(?:[./-][0-9]{1,4})?)"
    r"|сегодня|завтра|послезавтра"
    rf"|через\s+(?P<count>[0-9]+|{'|'.join(_NUMBERS)})\s+(?P<unit>день|дня|дней)"
    r"|до\s+конца\s+недели|к\s+следующему\s+понедельнику"
    r")(?!\w)"
)
_AMBIGUOUS = re.compile(
    r"\b(?:и|а|но|или|либо|вместо|после|раньше|позже|через|вчера|в\s+течение|"
    r"срок\w*\s+(?:действия|годности)|действител(?:ен|ьн\w*)|действующ\w*|"
    r"понедельник\w*|вторник\w*|сред[уаые]|четверг\w*|пятниц\w*|суббот\w*|воскресень\w*|"
    r"недел\w*|месяц\w*|\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|"
    r"августа|сентября|октября|ноября|декабря))\b"
)


def split_deadline(quote: str) -> tuple[str, date | int | str] | None:
    """Keep only a single leading or trailing term in a simple clause."""
    text = quote.casefold().strip().removesuffix(".").removesuffix("!")
    terms = list(_TERM.finditer(text))
    if len(terms) != 1:
        return None
    term = terms[0]
    before, after = text[: term.start()], text[term.end() :]
    if term["absolute"]:
        before = re.sub(r"\b(?:до|к)\s+$", "", before)
    if (
        (before and after)
        or re.search(r"[,;:!?№]", text)
        or _AMBIGUOUS.search(before + " " + after)
        or re.search(r"\b(?:от|за|с|ранее|не|на|период|дата|датой|номером)\s*$", before)
        or (after and not after[0].isspace())
        or (before and not before[-1].isspace())
        or any(start <= term.start() < end for start, end in quote_spans(text))
    ):
        return None
    clause = (before or after).strip()
    if raw := term["absolute"]:
        if not re.fullmatch(r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}", raw):
            return None
        try:
            return clause, datetime.strptime(raw, "%d.%m.%Y").date()
        except ValueError:
            return None
    if count := term["count"]:
        days = _NUMBERS.get(count)
        if days is None:
            if len(count) > 3 or count.startswith("0"):
                return None
            days = int(count)
        unit = "дней"
        if not 11 <= days % 100 <= 14:
            unit = {1: "день", 2: "дня", 3: "дня", 4: "дня"}.get(days % 10, unit)
        return (clause, days) if 1 <= days <= 365 and term["unit"] == unit else None
    return clause, term[0]


def promise_date(quote: str, received: int | None, tz: tzinfo) -> date | None:
    """Resolve one explicit term relative to the message, not the report time."""
    parsed = split_deadline(quote)
    if not parsed:
        return None
    _, term = parsed
    if isinstance(term, date):
        return term
    if not received or received <= 0:
        return None
    try:
        base = datetime.fromtimestamp(received, tz).date()
        if isinstance(term, int):
            days = term
        elif term.startswith("до"):
            days = 6 - base.weekday()
        elif term.startswith("к"):
            days = 7 - base.weekday()
        else:
            days = {"сегодня": 0, "завтра": 1, "послезавтра": 2}[term]
        return base + timedelta(days=days)
    except (ValueError, OverflowError, OSError):
        return None
