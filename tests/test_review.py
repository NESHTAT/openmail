from datetime import UTC, datetime, timedelta

from backend.db import engine, messages


def test_weekly_review_matches_local_midnight(register, monkeypatch):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    row = c.get("/api/mail/" + box).json()[0]
    stamp = datetime(2026, 12, 21, 21, 30, tzinfo=UTC)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return stamp.astimezone(tz)

    with engine.begin() as db:
        db.execute(
            messages.update()
            .where(messages.c.id == row["id"])
            .values(received=int(stamp.timestamp()) - 3600)
        )
    ref = c.post(
        "/api/memory/confirm/" + row["id"],
        json=dict(
            confirmed=True,
            note="Договор",
            quote=row["analysis"]["task"],
            kind="mine",
            due="2026-12-21",
        ),
    )
    assert ref.is_success
    monkeypatch.setattr("backend.agent.datetime", Clock)
    monkeypatch.setattr("backend.followups.datetime", Clock)
    for minutes, late in [(0, False), (180, True)]:
        for question in ("Сводка за сегодня", "Что я обещал за неделю?"):
            result = c.post(
                "/api/agent/" + box, json=dict(question=question, timezone_minutes=minutes)
            ).json()
            card = next(s for s in result["sources"] if s.get("key") == ref.json())
            assert card["late"] is late


def test_weekly_review(register):
    create, _ = register
    c, other = create(), create("another@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    first, second, third = c.get("/api/mail/" + box).json()
    now = datetime.now(UTC)
    yesterday = (now.date() - timedelta(days=1)).isoformat()
    with engine.begin() as db:
        db.execute(
            messages.update()
            .where(messages.c.id == second["id"])
            .values(received=int((now - timedelta(days=8)).timestamp()), draft="Мой текст")
        )
    for row, kind, state, quote in [
        (first, "mine", "done", first["analysis"]["task"]),
        (second, "mine", "active", second["analysis"]["task"]),
        (third, "theirs", "active", third["body"]),
    ]:
        assert c.post(
            "/api/memory/confirm/" + row["id"],
            json={
                "confirmed": True,
                "note": "Проверить",
                "quote": quote,
                "kind": kind,
                "due": yesterday,
                "state": state,
            },
        ).is_success
    path = "/api/agent/" + box
    body = {
        "question": "Пиксель, посмотри мою почту за неделю, найди все обещания, которые я дал, выдели просроченные задачи и подготовь ответы"
    }
    assert other.post(path, json=body).status_code == 404
    report = c.post(path, json=body).json()
    assert "проверено писем: 2" in report["reply"]
    assert "просрочено: 1" in report["reply"]
    late, request = report["sources"]
    assert late["late"] and late["draft"] == "Мой текст"
    assert request["id"] == first["id"] and "Пришлите комментарии" in request["text"]
    assert first["analysis"]["task"] not in request["text"]
    assert not c.get("/api/mail/" + box).json()[0]["draft"]
    assert c.post(path, json=body | {"offset": 1}).json()["sources"] == [request]


def test_monthly_agreements(register, monkeypatch):
    create, _ = register
    c, other = create(), create("another@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    path = "/api/agent/" + box
    for folder in ("SENT", "JUNK"):
        assert c.post("/api/folders/" + box, json=dict(folder=folder, enabled=True)).is_success
    mail = c.get("/api/mail/" + box).json()
    first, second, third = [r for r in mail if r["folder"] == "INBOX"]
    sent = next(r for r in mail if r["folder"] == "SENT")
    now = datetime.now(UTC)
    day = (now + timedelta(hours=12)).date()
    with engine.begin() as db:
        db.execute(
            messages.update()
            .where(messages.c.id == first["id"])
            .values(
                subject="Поставка для проекта Орбита",
                received=int((now - timedelta(days=20)).timestamp()),
            )
        )
        db.execute(
            messages.update()
            .where(messages.c.id == second["id"])
            .values(sender="Поставщик <shop@example.org>", draft="Уже написано")
        )
        db.execute(
            messages.update()
            .where(messages.c.id == third["id"])
            .values(subject="Закупка", received=int((now - timedelta(days=31)).timestamp()))
        )
        db.execute(messages.update().where(messages.c.folder == "JUNK").values(subject="Поставка"))
    for row, kind, delay in [(first, "mine", -1), (second, "theirs", 0), (third, "mine", -2)]:
        assert c.post(
            "/api/memory/confirm/" + row["id"],
            json=dict(
                confirmed=True,
                kind=kind,
                note="Проверить условия",
                quote=row["body"][:20],
                due=(day + timedelta(days=delay)).isoformat(),
            ),
        ).is_success
    q = "Пиксель, найди все договорённости с поставщиками за последний месяц. Что мы обещали, какие сроки пропустили и кому нужно ответить сегодня?"
    payload = dict(question=q, timezone_minutes=720)
    assert other.post(path, json=payload).status_code == 404
    report = c.post(path, json=payload).json()
    assert "Просрочено: 1. Срок сегодня: 1" in report["reply"]
    assert "Мы обещали: 1. Нам обещали: 1" in report["reply"]
    late, due, reply = report["sources"]
    assert late["id"] == first["id"] and late["late"] and late["draft"]
    assert due["saved"] and due["draft"] == "Уже написано"
    assert reply["id"] == second["id"] and reply["label"] == "Ждут вашего ответа"
    assert c.post(path, json=payload | {"offset": 2}).json()["sources"] == [reply]
    query = "Договорённости за месяц: shop@example.org"
    assert {r["id"] for r in c.post(path, json={"question": query}).json()["sources"]} == {
        second["id"]
    }

    def unexpected(*args, **kwargs):
        raise AssertionError("Local review must not contact a model")

    monkeypatch.setattr("backend.main.converse", unexpected)
    result = c.post(
        path,
        json=dict(
            question="Разбор месяца по проекту «Орбита»",
            ai=dict(consent=True, base="https://fixture.invalid", model="test"),
        ),
    ).json()
    assert result["localReport"]
    assert {r["id"] for r in result["sources"]} == {first["id"], sent["id"]}
    assert any("Возможное обещание" in r["label"] for r in result["sources"])
    drafts = {r["id"]: r["draft"] for r in c.get("/api/mail/" + box).json()}
    assert drafts[first["id"]] is None and drafts[second["id"]] == "Уже написано"
