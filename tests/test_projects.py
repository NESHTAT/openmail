from sqlalchemy import select

from backend.db import documents, engine, messages, projects


def test_project_summary_uses_saved_rules_and_local_sources(register, monkeypatch):
    create, _ = register
    c, other = create(), create("second@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    another = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    first, second, third = c.get("/api/mail/" + box).json()
    uid = c.post(
        "/api/projects/" + box, json=dict(name="Дизайн", terms=[first["files"][0], "Левин"])
    ).json()
    with engine.begin() as db:
        db.execute(
            documents.insert().values(
                message=first["id"], part=0, text="Договор на 120 000 ₽", version=1, sha256="test"
            )
        )
        db.execute(
            messages.update()
            .where(messages.c.id == second["id"])
            .values(body="Счёт на 700 EUR", draft="Мой ответ")
        )
        db.execute(
            messages.update()
            .where(messages.c.id == third["id"])
            .values(body="Другой проект 400 USD")
        )

    def unexpected(*args, **kwargs):
        raise AssertionError("Local project must not call a model")

    monkeypatch.setattr("backend.main.converse", unexpected)
    path = "/api/agent/" + box
    query = dict(
        question="Что происходит по проекту «Дизайн»?",
        ai=dict(consent=True, base="https://fixture.invalid", model="test"),
    )
    assert other.post(path, json=query | dict(project=uid)).status_code == 404
    assert c.post("/api/agent/" + another, json=query | dict(project=uid)).status_code == 404
    report = c.post(path, json=query).json()
    assert report == c.post(path, json=query | dict(current=third["id"])).json()
    assert report["localReport"] and "Вложений: 2" in report["reply"]
    assert report == c.post(path, json=query | dict(project=uid)).json()
    cards = (
        report["sources"]
        + c.post(path, json=query | dict(project=uid, offset=10)).json()["sources"]
    )
    assert len(cards) == report["total"]
    assert {s["id"] for s in cards} == {first["id"], second["id"]}
    assert any("120 000 ₽" in s["text"] and s["part"] == 0 for s in cards)
    assert any("700 EUR" in s["text"] for s in cards)
    assert any(s.get("draft") == "Мой ответ" for s in cards)
    assert [s["id"] for s in cards if s["label"].startswith("Хронология")] == [
        first["id"],
        second["id"],
    ]


def test_project_access_export_and_removal(register):
    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    another = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    path = "/api/projects/" + box
    rule = dict(name="Орбита", terms=[" Орбита ", "ОРБИТА", "design@example.org"])
    assert other.get(path).status_code == 404
    assert other.post(path, json=rule).status_code == 404
    for bad in ([], [" "], ["a"], ["a" * 121], ["ab"] * 21):
        assert c.post(path, json=rule | dict(terms=bad)).status_code == 422
    uid = c.post(path, json=rule).json()
    edit = path + "/" + uid + "?revision=1"
    assert other.post(edit, json=rule).status_code == 404
    assert other.post(edit + "&delete=true").status_code == 404
    assert c.post(edit.replace(box, another), json=rule).status_code == 409
    assert c.get("/api/projects/" + another).json() == []
    saved = c.get(path).json()
    assert saved[0]["terms"] == ["орбита", "design@example.org"]
    exported = c.get("/api/export").json()["accounts"]
    assert next(b for b in exported if b["id"] == box)["projects"] == saved
    assert c.post(edit, json=rule | dict(name="Новый проект")).is_success
    assert c.post(edit + "&delete=true").status_code == 409
    assert c.post(path + "/" + uid + "?revision=2&delete=true").is_success
    assert not c.get(path).json()
    assert len(c.get("/api/mail/" + box).json()) == 3
    assert c.post(path, json=rule).is_success
    assert c.post("/api/accounts/" + box + "/delete").is_success
    with engine.connect() as db:
        assert db.scalar(select(projects.c.id)) is None
