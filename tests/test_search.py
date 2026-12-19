from datetime import date, datetime

from sqlalchemy import update

from backend.db import documents, engine, messages
from backend.search import parse


def test_periods():
    today = date(2027, 1, 1)
    last, _ = parse("Покажи документы, которые присылали на прошлой неделе", today)
    assert (last.start, last.end) == (date(2026, 12, 21), date(2026, 12, 27))
    month, _ = parse("Найди все счета за последний месяц", today)
    assert not month.latest and month.start == date(2026, 12, 3) and month.end == today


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
