from backend.db import engine, messages


def test_contact_scope_and_group_replies(register, monkeypatch):
    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    path = "/api/mail/" + box
    first, second, third = c.get(path).json()
    with engine.begin() as db:

        def edit(row, **changes):
            db.execute(messages.update().where(messages.c.id == row["id"]).values(**changes))

        edit(first, sender='"Lee, Alex" <A@EXAMPLE.ORG>', thread="group")
        edit(
            second,
            folder="SENT",
            recipients="a@example.org, Alex <b@example.org>",
            thread="group",
            body="Когда пришлёте макеты?",
        )
        edit(third, sender="Alex <aa@example.org>", body="a@example.org")
    inbox, sent, unrelated = c.get(path).json()
    assert inbox["contacts"] == {"a@example.org": "Lee, Alex"}
    assert set(sent["contacts"]) == {"a@example.org", "b@example.org"}
    assert sent["analysis"]["waitingFor"] == "b@example.org"
    assert unrelated["contacts"] == {"aa@example.org": "Alex"}

    def unexpected(*args, **kwargs):
        raise AssertionError("Contacts are local")

    monkeypatch.setattr("backend.main.converse", unexpected)
    agent = "/api/agent/" + box
    query = dict(
        question="Сводка",
        contacts=["a@example.org"],
        ai=dict(consent=True, base="https://fixture.invalid", model="test"),
    )
    assert other.post(agent, json=query).status_code == 404
    report = c.post(agent, json=query).json()
    assert report["localReport"] and "Вы ждёте ответа: 0" in report["reply"]
    assert "Последнее письмо: " + first["subject"] in report["reply"]
    assert {s["id"] for s in report["sources"]} == {first["id"], second["id"]}
    group = c.post(agent, json=query | dict(contacts=list(sent["contacts"]))).json()
    assert "Вы ждёте ответа: 1" in group["reply"]
    assert "Загруженных писем в выборке: 2." in group["reply"]
    assert not c.post(agent, json=query | dict(contacts=["example.org"])).json()["sources"]
    assert c.post(agent, json=query | dict(contacts=[])).status_code == 422
