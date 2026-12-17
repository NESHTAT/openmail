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
