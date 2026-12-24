"""Compare two already indexed attachments without fetching mail or invoking a model."""

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, tuple_

from .db import accounts, documents, visible_folder
from .db import messages as m
from .document_diff import compare_text
from .search import thread_context

COMMAND = re.compile(
    r"^(?:пиксель,?\s+)?сравни\s+(?:версии|редакции)(?:\s+(?:файла|документа|договора))?\b",
    re.I,
)
QUOTED = r'[«„"]([^»“"\n]{1,250})[»“"]'
ARGUMENTS = re.compile(rf"{QUOTED}(?:\s+в переписке\s+{QUOTED})?", re.I)


def comparison_report(db, owner, account, question, minutes):
    question = question.strip().rstrip(".?! ")
    command = COMMAND.match(question)
    if not command:
        return None

    def result(reply, sources=None):
        return dict(reply=reply, sources=sources or [], localReport=True)

    args = ARGUMENTS.fullmatch(question[command.end() :].strip())
    if not args or not args[1].strip() or (args[2] and not args[2].strip()):
        return result("Укажите полное имя файла, например: Сравни версии файла «Договор.pdf».")
    filename = args[1].strip().casefold()
    contexts = None
    if args[2]:
        contexts = thread_context(db, owner, account, args[2].strip().casefold(), None)
        if not contexts:
            return result("Не нашёл цепочку с этой фразой в загруженной почте.")

    scope = (
        (accounts.c.owner == owner)
        & (m.c.account == account)
        & visible_folder.in_(["INBOX", "ARCHIVE", "SENT"])
    )
    stmt = (
        select(m.c.id, m.c.thread, m.c.received, m.c.files, m.c.subject)
        .join(accounts)
        .where(scope)
        .order_by(m.c.received.desc(), m.c.id)
        .execution_options(yield_per=100)
    )
    if db.dialect.name == "sqlite":
        stmt = stmt.where(func.json_array_length(m.c.files) > 0)
    pair = []
    with db.execute(stmt) as rows:
        for row in rows:
            if contexts is not None and row.thread not in contexts:
                continue
            parts = [i for i, name in enumerate(row.files) if name.casefold() == filename]
            if not parts:
                continue
            if not (row.thread or "").strip() or not row.received or row.received < 0:
                return result("Не могу установить цепочку или дату письма с этим файлом.")
            if pair and row.thread != pair[0][0].thread:
                return result(
                    "Файл встречается в нескольких цепочках. Добавьте к запросу: в переписке «название»."
                )
            if len(pair) == 2 and row.received < pair[-1][0].received:
                continue
            if len(parts) != 1 or (pair and row.received == pair[-1][0].received):
                return result(
                    "Несколько файлов с одинаковым именем и временем. Проверьте вложения вручную."
                )
            pair.append((row, parts[0]))
    if len(pair) != 2:
        return result("Нужны два письма одной цепочки с одинаковым именем вложения.")

    keys = [(row.id, part) for row, part in pair]
    indexed = {
        (doc.message, doc.part): doc
        for doc in db.execute(
            select(documents.c.message, documents.c.part, documents.c.text, documents.c.sha256)
            .join(m, m.c.id == documents.c.message)
            .join(accounts, accounts.c.id == m.c.account)
            .where(scope, tuple_(documents.c.message, documents.c.part).in_(keys))
        )
    }
    texts = {key: doc.text for key, doc in indexed.items()}
    tz = timezone(timedelta(minutes=minutes))
    sources = []
    for (row, part), label in zip(pair, ("Новое письмо", "Предыдущее письмо"), strict=True):
        try:
            stamp = datetime.fromtimestamp(row.received, tz)
        except (OverflowError, OSError, ValueError):
            return result("Не удалось определить дату письма с этим файлом.")
        read = bool(texts.get((row.id, part), "").strip())
        sources.append(
            dict(
                id=row.id,
                part=part,
                subject=row.files[part],
                label=f"{label} · {stamp:%d.%m.%Y %H:%M}",
                text=(row.subject or "Без темы") + ("" if read else " · нет извлечённого текста"),
            )
        )
    if not all(texts.get(key, "").strip() for key in keys):
        return result(
            "Сначала откройте и прочитайте оба вложения. Более старые файлы не подставляю.", sources
        )
    new, old = (texts[key] for key in keys)
    hashes = [(indexed[key].sha256 or "").lower() for key in keys]
    same_text = old.splitlines() == new.splitlines()
    incomplete = any(text.endswith("[сокращено]") or "[Лимит OCR:" in text for text in (old, new))
    warning = (
        "Извлечённый текст неполный. Изменения за его пределами не видны.\n" if incomplete else ""
    )
    if not all(re.fullmatch("[0-9a-f]{64}", digest) for digest in hashes):
        notice = "Не удалось сверить SHA-256 обоих файлов. Сравниваю только текст.\n"
    elif hashes[0] == hashes[1]:
        notice = "SHA-256 совпадают: при чтении это был один и тот же файл.\n"
        if not same_text:
            return result(
                notice + warning + "Результаты извлечения текста различаются. Это не правки файла. "
                "Сверьте текст с оригиналом.",
                sources,
            )
    else:
        notice = "Файлы различаются: SHA-256 не совпадают.\n"
        if same_text:
            return result(
                notice + warning + "Извлечённый текст совпадает. По нему причину различий "
                "определить нельзя. Проверьте оригиналы, включая оформление, изображения и свойства.",
                sources,
            )
    if not same_text:
        notice += "Сравниваю текст вложений по дате письма, не по номеру версии.\n"
    return result(
        notice + warning + compare_text(old, new),
        sources,
    )
