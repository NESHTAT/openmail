from datetime import date, datetime

from sqlalchemy import update

from backend.db import documents, engine, messages
from backend.document_diff import compare_text
from backend.search import excerpt, parse


def test_compare_text_flags_identical_excerpts_of_different_lengths():
    diff = compare_text("а" * 300, "а" * 301)
    assert "символов: 300" in diff and "символов: 301" in diff
    assert "В пропущенных фрагментах возможны изменения" in diff
    assert "сокращены" not in compare_text("а" * 220, "б" * 220)


def test_compare_text_handles_repeats_and_long_clauses():
    assert "совпадает" in compare_text("А\r\nБ", "А\nБ")
    assert "порядок" in compare_text("А\nБ", "Б\nА")
    assert "10 ₽ ×2" in compare_text("10 ₽\n10 ₽\n10 ₽", "10 ₽")
    assert "Даты —" not in compare_text("До 31.02.2025", "Без даты")
    assert "Суммы —" not in compare_text("-50 000 ₽", "−1 200 300 ₽")
    for size in (220, 221, 1000, 40000):
        prefix = "а" * (size // 2)
        suffix = "б" * (size - len(prefix) - len("разрешено"))
        diff = compare_text(prefix + "разрешено" + suffix, prefix + "запрещено" + suffix)
        assert "разрешено" in diff and "запрещено" in diff and len(diff) < 800
    assert len(compare_text("1 ₽\n" * 10000, "2 ₽\n" * 10000)) < 800


def test_compare_versions_locally(register, monkeypatch):
    create, _ = register
    c, other = create(), create("another@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    foreign = other.post("/api/accounts", json={"demo": True}).json()
    path = "/api/agent/" + box
    current, previous, oldest = c.get("/api/mail/" + box).json()
    query = "Сравни версии файла «Договор.pdf»"

    def unexpected(*args, **kwargs):
        raise AssertionError("Comparison must not contact a model or retrieve files")

    monkeypatch.setattr("backend.main.converse", unexpected)
    monkeypatch.setattr("backend.attachments.mailbox", unexpected)

    def ask(question=query):
        res = c.post(
            path,
            json=dict(
                question=question,
                current=current["id"],
                ai=dict(base="https://fixture.invalid", model="test", consent=True),
                timezone_minutes=180,
            ),
        )
        assert res.is_success and res.json()["localReport"]
        return res.json()

    def index(db, row, text):
        db.execute(
            documents.insert().values(
                message=row["id"], part=1, text=text, version="1", sha256="test"
            )
        )

    files = ["Приложение.txt", "договор.PDF"]
    with engine.begin() as db:
        db.execute(
            update(messages)
            .where(messages.c.account == foreign)
            .values(thread="other", files=files)
        )
        for i, row in enumerate([current, previous, oldest]):
            db.execute(
                update(messages)
                .where(messages.c.id == row["id"])
                .values(
                    subject="Орбита" if i == 1 else "Документы",
                    body="Вложение",
                    thread="versions",
                    files=files,
                    folder=["SENT", "ARCHIVE", "INBOX"][i],
                    received=1735689600 - 86400 * i,
                )
            )
        index(db, current, "Сумма 60 000 ₽\nДо 15.01.2025\nС доставкой")
        index(db, oldest, "Старая копия 1 ₽")
    assert other.post(path, json={"question": query}).status_code == 404
    assert not ask("Сравни версии файла")["sources"]
    incomplete = ask()
    assert "прочитайте" in incomplete["reply"] and "60 000" not in incomplete["reply"]
    assert [s["id"] for s in incomplete["sources"]] == [current["id"], previous["id"]]
    with engine.begin() as db:
        index(db, previous, "Сумма 50 000 ₽\nДо 10.01.2025\nСамовывоз")
    report = ask()
    assert all(s["part"] == 1 for s in report["sources"])
    assert "01.01.2025 03:00" in report["sources"][0]["label"]
    for text in ["60 000 ₽", "50 000 ₽", "15.01.2025", "10.01.2025", "С доставкой", "Самовывоз"]:
        assert text in report["reply"]
    assert "Старая копия" not in report["reply"]
    with engine.begin() as db:
        db.execute(
            update(messages)
            .where(messages.c.id == oldest["id"])
            .values(received=1735689600 - 86400)
        )
    assert not ask()["sources"]
    with engine.begin() as db:
        db.execute(
            update(messages)
            .where(messages.c.id == oldest["id"])
            .values(thread="other", subject="Орбита")
        )
    assert "нескольких цепочках" in ask()["reply"]
    assert not ask(query + " в переписке „ОРБИТА“")["sources"]
    with engine.begin() as db:
        db.execute(
            update(messages).where(messages.c.id == oldest["id"]).values(subject="Другой проект")
        )
    assert ask(query + " в переписке „ОРБИТА“") == report
    with engine.begin() as db:
        db.execute(update(messages).where(messages.c.id == oldest["id"]).values(folder="JUNK"))
    assert ask() == report
    with engine.begin() as db:
        db.execute(
            update(documents)
            .where(documents.c.message.in_([current["id"], previous["id"]]))
            .values(text="Заголовок\n[сокращено]")
        )
    assert "Не удалось сверить SHA-256" in ask()["reply"]
    with engine.begin() as db:
        for row, suffix in [(current, "a"), (previous, "b")]:
            db.execute(
                update(documents)
                .where(documents.c.message == row["id"])
                .values(sha256="a" * 63 + suffix)
            )
    reply = ask()["reply"]
    assert "неполный" in reply and "Файлы различаются" in reply and "текст совпадает" in reply
    assert "a" * 63 not in reply
    with engine.begin() as db:
        db.execute(
            update(documents).where(documents.c.message == previous["id"]).values(sha256="A" * 64)
        )
    assert "SHA-256 совпадают" in ask()["reply"]
    with engine.begin() as db:
        db.execute(
            update(documents).where(documents.c.message == previous["id"]).values(text="Цена 10 ₽")
        )
    reply = ask()["reply"]
    assert "Это не правки файла" in reply and "убрано" not in reply and "неполный" in reply
    with engine.begin() as db:
        db.execute(
            update(documents).where(documents.c.message == previous["id"]).values(sha256="b" * 64)
        )
    reply = ask()["reply"]
    assert "Файлы различаются" in reply and "Суммы — убрано: 10 ₽" in reply
    for changes in [dict(received=1735689600), dict(thread=""), dict(files=files + files)]:
        with engine.begin() as db:
            db.execute(
                update(messages)
                .where(messages.c.id == previous["id"])
                .values(dict(thread="versions", received=1735689600 - 86400, files=files) | changes)
            )
        assert not ask()["sources"]


def test_document_context_search(register, monkeypatch):
    create, _ = register
    c, other = create(), create("another@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    foreign = other.post("/api/accounts", json={"demo": True}).json()
    path = "/api/agent/" + box
    intro, scan, unrelated = c.get("/api/mail/" + box).json()
    with engine.begin() as db:
        for row, folder, thread, body, names in [
            (intro, "ARCHIVE", "a", "Обсудили запуск Орбиты. Договор на 900 000 ₽.", []),
            (scan, "INBOX", "a", "Во вложении.", ["scan.pdf", "Счёт.pdf", "Договор.docx"]),
            (unrelated, "SENT", "b", "Иной клиент.", ["Договор.pdf"]),
        ]:
            db.execute(
                update(messages)
                .where(messages.c.id == row["id"])
                .values(folder=folder, thread=thread, subject="Обсуждение", body=body, files=names)
            )
        db.execute(
            documents.insert().values(
                message=scan["id"],
                part=0,
                text="Договор поставки на 50 000 ₽",
                version=1,
                sha256="test",
            )
        )
        db.execute(
            update(messages)
            .where(messages.c.account == foreign)
            .values(thread="b", subject="Запуск Орбиты")
        )

    def unexpected(*args, **kwargs):
        raise AssertionError("Document search must remain local")

    monkeypatch.setattr("backend.main.converse", unexpected)

    def ask(question, offset=0):
        res = c.post(
            path,
            json=dict(
                question=question,
                offset=offset,
                ai=dict(base="https://fixture.invalid", model="test", consent=True),
            ),
        ).json()
        assert res["localReport"]
        return res

    q = "Найди договоры в переписке «запуск Орбиты»"
    result = ask(q)
    assert result["total"] == 2
    first, second = result["sources"]
    assert first["id"] == scan["id"] and first["part"] == 0
    assert first["subject"] == "scan.pdf" and "поставки" in first["text"]
    assert "Обсудили запуск Орбиты" in first["text"]
    assert second["part"] == 2 and second["subject"] == "Договор.docx"
    assert ask(q, 1)["sources"] == [second]
    assert ask(q + " больше 100 000 ₽")["total"] == 0
    assert ask(q + " на сумму 50 000 ₽")["sources"] == [first]
    assert ask("Покажи счета из переписки «Орбиты»")["sources"][0]["part"] == 1
    assert ask("Найди вложения в переписке «Орбиты»")["total"] == 3
    assert ask("Найди договоры во вложениях")["total"] == 3
    assert ask("Найди договоры от Левин во вложениях")["total"] == 2
    assert ask("Найди договоры в переписке Орбиты")["total"] == 0
    assert ask("Найди договоры «поставки» в переписке «Орбиты»")["total"] == 1
    assert ask("Найди договоры во вложениях «поставки»")["total"] == 1
    assert ask("Найди договоры в переписке «Орбиты» «поставки»")["total"] == 1
    assert other.post(path, json={"question": q}).status_code == 404
    with engine.begin() as db:
        db.execute(
            documents.insert().values(
                message=scan["id"], part=1, text="Баланс 200 000 ₽", version=1, sha256="test"
            )
        )
    assert ask(q + " больше 100 000 ₽")["total"] == 0
    assert ask("Найди счета в переписке «Орбиты» больше 100 000 ₽")["total"] == 1
    with engine.begin() as db:
        db.execute(update(messages).where(messages.c.id == intro["id"]).values(folder="JUNK"))
    assert ask(q)["total"] == 0
    with engine.begin() as db:
        db.execute(update(messages).where(messages.c.account == box).values(thread=""))
        db.execute(update(messages).where(messages.c.id == intro["id"]).values(folder="INBOX"))
    assert ask(q)["total"] == 0


def test_context_uses_newest_matching_message(register):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    path = "/api/agent/" + box
    rows = c.get("/api/mail/" + box).json()
    with engine.begin() as db:
        for i, subject in enumerate(["Орбита: начало", "Орбита: согласовано", "Готово"]):
            db.execute(
                update(messages)
                .where(messages.c.id == rows[i]["id"])
                .values(
                    thread="same",
                    body="",
                    subject=subject,
                    files=["Договор.pdf"] if i == 2 else [],
                    received=int(datetime.fromisoformat(f"2026-0{i + 1}-01T12:00:00Z").timestamp()),
                )
            )
    q = "Найди договоры в переписке «Орбита» от Белова"

    def ask(query):
        return c.post(path, json={"question": query}).json()["sources"]

    (hit,) = ask(q)
    assert hit["id"] == rows[2]["id"] and hit["part"] == 0
    assert "В другом письме цепочки: «Орбита: согласовано»" in hit["text"]
    assert ask(q + " за март 2026") == [hit]
    assert not ask(q + " за февраль 2026")
    c.post("/api/projects/" + box, json=dict(name="Макеты", terms=["Готово"]))
    assert not ask(q + " по проекту «Макеты»")
    with engine.begin() as db:
        db.execute(
            update(messages).where(messages.c.id == rows[2]["id"]).values(subject="Орбита: Готово")
        )
    assert "В этом письме: «Орбита: Готово»" in ask(q + " по проекту «Макеты»")[0]["text"]


def test_periods():
    today = date(2027, 1, 1)
    last, _ = parse("Покажи документы, которые присылали на прошлой неделе", today)
    assert (last.start, last.end) == (date(2026, 12, 21), date(2026, 12, 27))
    month, _ = parse("Найди все счета за последний месяц", today)
    assert not month.latest and month.start == date(2026, 12, 3) and month.end == today


def test_price_range_matches_one_amount():
    today = date(2026, 12, 30)
    filters, _ = parse("Найди счета от 100 до 200,50 евро от Мирова за март 2026", today)
    assert filters.sender == "мирова" and filters.start == date(2026, 3, 1)
    assert not excerpt("Счёт: 99 EUR и 201 EUR, 150 USD", filters)
    assert excerpt("Счёт: 100 €", filters)
    assert excerpt("Счёт: 200,50 EUR", filters)
    assert not excerpt("Счёт: 200,51 EUR", filters)
    for words in ["не больше", "не   более", "до", "не выше", "не дороже"]:
        cap, _ = parse(f"Покажи счета от Мирова {words} 50 000 ₽", today)
        assert cap.sender == "мирова"
        assert excerpt("Счёт 50 000 руб.", cap)
        assert not excerpt("Счёт 50 000,01 руб.", cap)
    phrase, _ = parse("Покажи письма «не больше 100 рублей»", today)
    assert phrase.amount is None and phrase.text == "не больше 100 рублей"


def test_calendar_periods():
    today = date(2027, 1, 1)
    for query, start, end in [
        ("с 1 по 15 марта 2026", "2026-03-01", "2026-03-15"),
        ("с 29 декабря по 1 января 2027", "2026-12-29", "2027-01-01"),
        ("с 30.12.2026 по 01.01", "2026-12-30", "2027-01-01"),
        ("за 29 февраля 2024", "2024-02-29", "2024-02-29"),
        ("за 31.12", "2026-12-31", "2026-12-31"),
        ("за 7 дней", "2026-12-26", "2027-01-01"),
    ]:
        filters, _ = parse("Покажи письма от Мирова " + query, today)
        assert filters.sender == "мирова"
        assert (filters.start, filters.end) == (date.fromisoformat(start), date.fromisoformat(end))
    quoted, _ = parse("Найди письма «с 1 по 15 марта»", today)
    assert quoted.start is None and quoted.text == "с 1 по 15 марта"


def test_search_sources_dates_and_isolation(register, monkeypatch):
    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json=dict(demo=True)).json()
    foreign = other.post("/api/accounts", json=dict(demo=True)).json()
    path = "/api/agent/" + box
    project = c.post("/api/projects/" + box, json=dict(name="Дизайн", terms=["Орбита"])).json()
    first, second, third = c.get("/api/mail/" + box).json()
    with engine.begin() as db:
        for row, stamp in zip(
            [first, second, third],
            ["2026-02-28T21:00:00Z", "2026-03-31T20:59:59Z", "2026-03-31T21:00:00Z"],
            strict=True,
        ):
            db.execute(
                update(messages)
                .where(messages.c.id == row["id"])
                .values(
                    received=int(datetime.fromisoformat(stamp).timestamp()),
                    body="Счёт на 50 000 ₽. Договор на 110 000 EUR",
                )
            )
        db.execute(
            documents.insert().values(
                message=first["id"],
                part=0,
                text="Счёт на 50\u00a0000,01 руб.",
                version=1,
                sha256="test",
            )
        )
        db.execute(
            documents.insert().values(
                message=first["id"], part=1, text="Баланс 900 000 ₽", version=1, sha256="test"
            )
        )

    def unexpected(*args, **kwargs):
        raise AssertionError("Search cannot call a model")

    monkeypatch.setattr("backend.main.converse", unexpected)

    def ask(question, **kwargs):
        result = c.post(
            path,
            json=dict(
                question=question,
                timezone_minutes=180,
                ai=dict(base="https://fixture.invalid", model="test", consent=True),
                **kwargs,
            ),
        )
        assert result.is_success and result.json()["localReport"]
        return result.json()["sources"]

    query = "Найди счета за март 2026 больше 50 000 рублей"
    assert [r["part"] for r in ask("Поиск", filters=dict(text="бАЛАНС"))] == [1]
    assert len(ask("Поиск", filters=dict(text="дОгОвОр", kind="mail"))) == 3
    hits = ask(query)
    assert ask("Найди счета от Мирова от 50 000,01 до 51 000 рублей за март 2026") == hits
    assert ask("Найди счета во вложениях не больше 50 000,01 ₽") == hits
    assert not ask("Найди счета во вложениях меньше 50 000,01 ₽")
    assert not ask("Найди счета от 50 000 RUB до 60 000 USD")
    assert not ask("Найди счета от 10 до 60 000 GBP")
    assert not ask("Найди счета от 10 до 60 тысяч рублей")
    assert not ask("Найди счета от 50 000 до 10 000 ₽")
    assert ask("Найди счета с 1 по 15 марта 2026 больше 50 000 рублей") == hits
    assert [r["id"] for r in ask("Покажи письма за 31.03.2026")] == [second["id"]]
    assert [r["id"] for r in ask("Покажи письма с 01.03.2026 по 31.03.2026")] == [
        second["id"],
        first["id"],
    ]
    assert not ask("Найди счета за 29 февраля 2026")
    assert not ask("Покажи письма с 15 по 1 марта 2026")
    assert len(hits) == 1 and hits[0]["id"] == first["id"] and hits[0]["part"] == 0
    assert "50\u00a0000,01" in hits[0]["text"]
    assert ask("Найди счета от Мирова по проекту «Дизайн» больше 50 000 ₽") == hits
    assert (
        ask(
            "Поиск",
            filters=dict(kind="invoice", project=project, amount="50000.01", comparison="eq"),
        )
        == hits
    )
    assert ask("Найди счета от Левин больше 50 000 ₽") == []
    assert not ask("Найди счета по проекту «Нет проекта»")
    assert not ask("Покажи договоры на сумму больше 100 000 рублей")
    result = ask("Покажи договоры за март 2026 больше 100 000 EUR")
    assert [r["id"] for r in result] == [second["id"], first["id"]]
    assert ask("Найди последнюю версию договора за март 2026", previous=[third["id"]]) == result[:1]
    assert other.post(path, json={"question": query}).status_code == 404
    assert not other.post(
        "/api/agent/" + foreign, json=dict(question="Поиск", filters=dict(project=project))
    ).json()["sources"]
    with engine.begin() as db:
        db.execute(update(messages).where(messages.c.id == first["id"]).values(folder="JUNK"))
    assert not ask(query)


def test_supplier_waiting(register):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    first, second, _ = c.get("/api/mail/" + box).json()
    with engine.begin() as db:
        for row, subject in [(first, "Отгрузка"), (second, "Встреча")]:
            db.execute(
                update(messages)
                .where(messages.c.id == row["id"])
                .values(folder="SENT", subject=subject, body="Когда пришлёте макеты?")
            )
    result = c.post(
        "/api/agent/" + box, json={"question": "Какие поставщики мне ещё не ответили?"}
    ).json()
    assert [r["id"] for r in result["sources"]] == [first["id"]]
