from sqlalchemy import select

from backend import sandbox
from backend.db import engine, memory
from backend.documents import extract


def test_memory_requires_explicit_confirmation_and_source(register):
    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    mid = c.get("/api/mail/" + box).json()[0]["id"]
    path = "/api/memory/confirm/" + mid
    data = dict(quote="Проверьте макеты до пятницы.", note="Проверить экраны", kind="mine")
    assert c.post(path, json=data).status_code == 422
    data["confirmed"] = True
    assert c.post(path, json=data | dict(quote="Не было в письме")).status_code == 422
    assert c.post(path, json=data | dict(part=0)).status_code == 422
    assert other.post(path, json=data).status_code == 404
    assert c.get("/api/memory/" + box).json() == []
    ref = c.post(path, json=data | dict(due="2026-01-03")).json()
    assert c.get("/api/me").json()["accounts"][0]["next_due"] == "2026-01-03"
    assert other.get("/api/me").json()["accounts"] == []
    assert other.get("/api/memory/" + box).status_code == 404
    assert c.get("/api/export").json()["accounts"][0]["memory"][0]["quote"] == data["quote"]
    query = {"question": "Что я обещал?"}
    assert c.post("/api/agent/" + box, json=query).json()["sources"][0]["id"] == mid
    edit = "/api/memory/edit/" + ref
    change = dict(
        note="Согласовать новые экраны", kind="mine", revision=1, due="2026-01-03", state="done"
    )
    assert other.post(edit, json=change).status_code == 404
    assert c.post(edit, json=change).is_success
    assert c.get("/api/me").json()["accounts"][0]["next_due"] is None
    assert c.post(edit, json=change).status_code == 409
    assert not c.post("/api/agent/" + box, json=query).json()["sources"]
    delete = "/api/memory/delete/" + ref
    assert other.post(delete + "?revision=2").status_code == 404
    assert c.post(delete + "?revision=1").status_code == 409
    assert c.post(delete + "?revision=2").is_success
    assert c.get("/api/memory/" + box).json() == []


def test_forget_document_keeps_mail_facts(register, monkeypatch):
    c = register[0]()
    monkeypatch.setattr(sandbox, "request", extract)
    box = c.post("/api/accounts", json={"demo": True}).json()
    mid = c.get("/api/mail/" + box).json()[0]["id"]
    path = "/api/memory/confirm/" + mid
    doc = "/api/documents/" + mid + "/0"
    assert c.post(doc).is_success
    data = dict(note="Каталог проверяется", kind="fact", confirmed=True, quote="На проверке")
    assert c.post(path, json=data).status_code == 422
    assert c.post(path, json=data | dict(part=0)).is_success
    assert c.post(
        path, json=data | dict(quote="Обновила первый экран", note="Первый экран обновлён")
    ).is_success
    assert c.post(doc + "/remove").is_success
    facts = c.get("/api/memory/" + box).json()
    assert len(facts) == 1 and facts[0]["part"] is None
    assert c.post("/api/accounts/" + box + "/delete").is_success
    with engine.connect() as db:
        assert not db.scalar(select(memory.c.id))
