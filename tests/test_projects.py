from sqlalchemy import select

from backend.db import engine, projects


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
