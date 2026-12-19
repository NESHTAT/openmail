def test_contact_specific_reply_only_for_single_recipient():
    from types import SimpleNamespace

    from backend.agent import suggested_reply

    row = SimpleNamespace(
        pixel={
            "tone": "Кратко",
            "contacts": [{"contact": "partner@example.org", "tone": "Официальный"}],
        },
        folder="SENT",
        recipients="Мария <Partner@example.org>",
        subject="Договор",
    )
    assert suggested_reply(row).startswith("Добрый день, Мария!")
    row.recipients += ", other@example.org"
    assert suggested_reply(row) == "Спасибо! Какие детали важно учесть?"


def test_pixel_styles_are_scoped_explicit_and_reversible(register):
    create, _ = register
    c, other = create(), create("second@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    second = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    path = "/api/pixel/" + box
    initial = dict(revision=0, tone="Деловой", by_name=True, contacts=[])
    assert c.get(path).json() == initial
    assert other.get(path).status_code == other.post(path, json=initial).status_code == 404
    item = dict(contact="Анна Мирова", tone="Дружелюбный")
    custom = initial | dict(tone="Кратко", contacts=[item])
    assert c.post(path, json=initial | dict(tone="other")).status_code == 422
    assert (
        c.post(
            path, json=custom | dict(contacts=[item, item | dict(contact="анна мирова")])
        ).status_code
        == 422
    )
    assert c.post(path, json=custom).json()["revision"] == 1
    assert c.post(path, json=initial).status_code == 409
    assert c.get("/api/pixel/" + second).json() == initial
    assert c.post("/api/pixel/" + second, json=custom).status_code == 422
    rows = c.get("/api/mail/" + box).json()

    def reply(i):
        return c.post(
            "/api/agent/" + box, json={"current": rows[i]["id"], "question": "Что ответить?"}
        ).json()["reply"]

    assert "Привет, Анна!" in reply(0)
    assert "Спасибо! Какие детали" in reply(1)
    assert c.post(path, json=custom | dict(revision=1, by_name=False)).is_success
    assert "Привет!" in reply(0) and "Анна" not in reply(0)
    assert c.post(path, json=initial | dict(revision=2)).is_success
    assert "Здравствуйте, Анна!" in reply(0)
    assert c.post(
        "/api/message/" + rows[0]["id"], json=dict(draft="Мой текст", previous_draft="")
    ).is_success
    assert reply(0) == "Мой текст"
    exported = c.get("/api/export").json()["accounts"]
    assert next(a for a in exported if a["id"] == box)["pixel"]["contacts"] == []


def test_reply_library_scope_validation_conflict_and_export(register):
    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    second = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    path = "/api/replies/" + box
    empty = dict(revision=0, signature="", templates=[])
    item = dict(name="Ответ", text="Спасибо, {имя}!")
    data = dict(revision=0, signature="Команда", templates=[item])
    assert c.get(path).json() == empty
    assert other.get(path).status_code == other.post(path, json=data).status_code == 404
    for bad in (
        [item, item | dict(name=" ответ ")],
        [item | dict(text=" ")],
        [item | dict(text="a" * 1001)],
        [item | dict(name=str(i)) for i in range(21)],
    ):
        assert c.post(path, json=data | dict(templates=bad)).status_code == 422
    assert c.post(path, json=data).json() == data | dict(revision=1)
    assert c.post(path, json=empty).status_code == 409
    assert c.get(path).json() == data | dict(revision=1)
    assert c.get("/api/replies/" + second).json() == empty
    boxes = c.get("/api/export").json()["accounts"]
    assert next(b for b in boxes if b["id"] == box)["replies"] == dict(
        signature="Команда", templates=[item]
    )
    assert c.post(path, json=empty | dict(revision=1)).json() == empty | dict(revision=2)
