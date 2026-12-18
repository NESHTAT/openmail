from sqlalchemy import select

from backend.db import engine, messages
from backend.worker import reconcile


def test_local_state_and_restore(register):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    url = "/api/organize/folders/" + box
    key = c.post(url, json={"name": "Работа"}).json()["id"]
    assert c.post(url, json={"name": " работа "}).status_code == 409
    rows = c.get("/api/mail/" + box).json()
    items = [dict(id=r["id"], revision=0, folder=key, unread=0) for r in rows]
    assert c.post("/api/organize", json=dict(items=items)).json() == {"count": len(rows)}
    assert c.get("/api/me").json()["accounts"][0]["unread"] == 0
    with engine.begin() as db:
        original = db.execute(select(messages)).all()
        assert all(r.folder == "INBOX" for r in original)
        known = {(r.epoch, r.uid): r for r in original}
        reconcile(
            db,
            box,
            "INBOX",
            known,
            original[0].epoch,
            {original[0].uid: True},
            {},
            {r.uid for r in original[1:]},
        )
    moved = c.get("/api/mail/" + box).json()
    assert len(moved) == len(rows)
    assert all(r["local_folder"] == key and not r["unread"] for r in moved)
    assert c.post(url, json=dict(id=key, before="Работа", name="Дела")).is_success
    assert c.post(url, json=dict(id=key, before="Работа")).status_code == 409
    assert c.post(url, json=dict(id=key, before="Дела")).is_success
    assert c.post(
        "/api/organize", json=dict(items=[dict(id=r["id"], revision=2, unread=None) for r in rows])
    ).is_success
    restored = c.get("/api/mail/" + box).json()
    assert all(r["folder"] == "INBOX" for r in restored)
    assert next(r for r in restored if r["id"] == original[0].id)["unread"] == 1


def test_batch_is_atomic_and_private(register):
    c, other = register[0](), register[0]("other@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    foreign = other.post("/api/accounts", json={"demo": True}).json()
    first, second, *_ = c.get("/api/mail/" + box).json()
    third = other.get("/api/mail/" + foreign).json()[0]
    assert other.post("/api/organize/folders/" + box, json={"name": "Дела"}).status_code == 404

    def move(*rows):
        return c.post(
            "/api/organize",
            json={"items": [dict(id=r["id"], folder="TRASH", revision=0) for r in rows]},
        )

    assert move(second).is_success
    assert move(first, second).status_code == 409
    assert move(first, third).status_code == 404
    assert move(first, first).status_code == 422
    assert move(first).is_success
