from backend.db import engine, messages
from backend.worker import record


def test_sorting_preview_priority_and_manual_override(register):
    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json=dict(demo=True)).json()
    path = "/api/rules/" + box
    mail = "/api/mail/" + box
    first = c.get(mail).json()[0]
    original = first["analysis"]
    rules = [
        dict(field="files", phrase=".CSV", category="Поставщики", enabled=True),
        dict(field="subject", phrase="орБИта", category="Клиенты", enabled=True),
        dict(field="body", phrase="реквизиты", category="Срочное", enabled=False),
        dict(field="sender", phrase="левин", category="Закупки", enabled=True),
    ]
    body = dict(revision=0, rules=rules)
    assert other.get(path).status_code == 404
    for suffix in ("", "?preview=true"):
        assert other.post(path + suffix, json=body).status_code == 404
    for bad in (dict(phrase="  "), dict(field="secret"), dict(category="Другое")):
        assert c.post(path, json=dict(revision=0, rules=[rules[0] | bad])).status_code == 422
    assert c.post(path, json=body | dict(rules=rules * 11)).status_code == 422
    preview = c.post(path + "?preview=true", json=body).json()
    assert preview["counts"] == [1, 0, 0, 1]
    assert c.get(path).json() == dict(revision=0, rules=[])
    assert "rule_category" not in c.get(mail).json()[0]
    assert c.post(path, json=body).is_success
    assert c.post(path, json=body | dict(rules=[])).status_code == 409
    first = c.get(mail).json()[0]
    assert first["rule_category"] == "Поставщики" and first["analysis"] == original
    edit = "/api/message/" + first["id"]
    assert c.post(edit, json=dict(category="Личное")).is_success
    assert "rule_category" not in c.get(mail).json()[0]
    assert c.post(path + "?preview=true", json=dict(revision=1, rules=rules)).json()["counts"] == [
        0,
        0,
        0,
        1,
    ]
    assert c.post(edit, json=dict(category="")).is_success
    assert c.get(mail).json()[0]["rule_category"] == "Поставщики"
    assert c.post(path, json=dict(revision=1, rules=rules[1:])).is_success
    assert c.get(mail).json()[0]["rule_category"] == "Клиенты"
    exported = c.get("/api/export").json()["accounts"][0]
    assert exported["rules"] == rules[1:]
    assert all(not m["category"] for m in exported["messages"])
    assert c.post(path, json=dict(revision=2, rules=[])).is_success
    assert c.get(mail).json()[0]["analysis"] == original
    assert "rule_category" not in c.get(mail).json()[0]


def test_rules_on_new_messages_and_excluded_folders(register):
    c = register[0]()
    box = c.post("/api/accounts", json=dict(demo=True)).json()
    rule = dict(field="body", phrase="доставка", category="Закупки")
    assert c.post("/api/rules/" + box, json=dict(revision=0, rules=[rule])).is_success
    with engine.begin() as db:
        for i, folder in enumerate(["INBOX", "ARCHIVE", "JUNK", "TRASH", "SENT", "INBOX"]):
            item = dict(
                subject="Запрос",
                body="Доставка" + (" пароль" if i == 5 else ""),
                sender="a@example.org",
                recipients="b@example.org",
                received=100 + i,
                thread=str(i),
                files=[],
            )
            db.execute(messages.insert().values(**record(box, "1", 100 + i, True, item, folder)))
    rows = c.get("/api/mail/" + box).json()
    assert sorted(m["folder"] for m in rows if m.get("rule_category")) == ["ARCHIVE", "INBOX"]
    assert rows[-6]["analysis"]["category"] == "Подозрительное"
