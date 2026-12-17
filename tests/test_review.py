from datetime import UTC, datetime, timedelta

from backend.db import engine, messages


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
