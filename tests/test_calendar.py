from sqlalchemy import select

from backend.db import engine, events, messages
from backend.worker import reconcile


def test_calendar_access_retention_and_revision(register):
    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json=dict(demo=True)).json()
    mail = c.get("/api/mail/" + box).json()[-1]
    add = "/api/calendar/add/" + mail["id"]
    path = "/api/calendar/" + box
    event = dict(kind="reply", day="2028-02-29", title="Уточнить сроки")
    assert other.post(add, json=event).status_code == 404
    assert other.get(path).status_code == 404
    assert other.get(path + "/export.ics?month=2028-02").status_code == 404
    for bad in [
        dict(clock="27:05"),
        dict(day="2027-02-29"),
        dict(minutes=-1),
        dict(title="  "),
        dict(title="Встреча\r\nATTENDEE:test"),
    ]:
        assert c.post(add, json=event | bad).status_code == 422
    uid = c.post(add, json=event).json()
    assert c.get("/api/me").json()["accounts"][0]["next_event"] == event["day"]
    assert c.get("/api/export").json()["accounts"][0]["events"] == c.get(path).json()
    edit = "/api/calendar/edit/" + uid + "?revision=1"
    delete = "/api/calendar/delete/" + uid + "?revision="
    assert other.post(edit, json=event).status_code == 404
    assert other.post(delete + "1").status_code == 404
    assert c.post(edit, json=event | dict(state="done")).is_success
    assert c.get("/api/me").json()["accounts"][0]["next_event"] is None
    assert c.post(edit, json=event).status_code == 409
    assert c.post(delete + "1").status_code == 409
    assert c.post(delete + "2").is_success
    assert not c.get(path).json()
    assert c.post(add, json=event).is_success
    with engine.begin() as db:
        row = db.execute(select(messages).where(messages.c.id == mail["id"])).one()
        known = {(row.epoch, row.uid): row}
        reconcile(db, box, "INBOX", known, row.epoch, {}, {}, {row.uid})
        assert db.scalar(select(events.c.id))
        reconcile(db, box, "INBOX", known, row.epoch, {}, {}, set())
        assert not db.scalar(select(events.c.id))


def test_calendar_ics_folding_escaping_and_scope(register):
    c = register[0]()
    box = c.post("/api/accounts", json=dict(demo=True)).json()
    mail = c.get("/api/mail/" + box).json()[0]
    path = "/api/calendar/add/" + mail["id"]
    event = dict(
        kind="meeting",
        day="2027-01-31",
        clock="23:45",
        minutes=45,
        title="Обсудить, согласовать; " + "макеты " * 12 + "✓",
    )
    uid = c.post(path, json=event).json()
    assert c.post(path, json=event | dict(title="В феврале", day="2027-02-01")).is_success
    assert c.post(path, json=event | dict(title="Завершено", state="done")).is_success
    assert c.post(
        "/api/memory/confirm/" + mail["id"],
        json=dict(
            note="Срок\nEND:VEVENT",
            kind="mine",
            due="2027-01-15",
            quote=mail["analysis"]["task"],
            confirmed=True,
        ),
    ).is_success
    result = c.get("/api/calendar/" + box + "/export.ics?month=2027-01")
    assert result.headers["content-type"].startswith("text/calendar")
    assert max(map(len, result.content.split(b"\r\n"))) <= 75
    ics = result.content.decode().replace("\r\n ", "")
    assert ics.count("\r\nEND:VEVENT\r\n") == 2
    assert "UID:" + uid + "@openmail.invalid" in ics
    assert "DTSTART:20270131T234500\r\nDURATION:PT45M" in ics
    assert "DTSTART;VALUE=DATE:20270115" in ics
    assert "Обсудить\\, согласовать\\; " in ics and "✓" in ics
    assert "Срок\\nEND:VEVENT" in ics
    assert all(
        v not in ics
        for v in ("В феврале", "Завершено", mail["subject"], mail["sender"], mail["body"])
    )
