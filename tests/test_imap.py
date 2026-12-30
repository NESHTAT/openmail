import socket
import socketserver
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from time import perf_counter

import pytest
from sqlalchemy import select

from backend import connector, worker
from backend.db import accounts, engine, messages


class FixtureIMAP(socketserver.StreamRequestHandler):
    def handle(self):
        state = self.server.state
        self.wfile.write(b"* OK fixture\r\n")
        for line in self.rfile:
            tag, cmd = line.rstrip().split(b" ", 1)
            reply = b""
            if cmd == b"CAPABILITY":
                reply = b"* CAPABILITY IMAP4rev1\r\n"
            elif cmd.startswith(b"LOGIN "):
                if "barrier" in state:
                    state["barrier"].wait(timeout=8)
                if state.get("expired"):
                    self.wfile.write(tag + b" NO auth failed\r\n")
                    continue
            elif cmd.startswith(b"LIST "):
                reply = state.get("folders", b'* LIST (\\Sent) "/" "Sent Items"\r\n')
            elif cmd in (b"EXAMINE INBOX", b'EXAMINE "Sent Items"', b'EXAMINE "Archive"'):
                state.setdefault("selected", []).append(cmd)
                if cmd == b'EXAMINE "Archive"':
                    state = state["archive"]
                reply = b"* OK [UIDVALIDITY %d] epoch\r\n" % state["epoch"]
            elif cmd.startswith(b"UID SEARCH SINCE "):
                if gate := state.get("gate"):
                    gate[0].set()
                    if not gate[1].wait(timeout=10):
                        return
                if state["fail"]:
                    return
                reply = b"* SEARCH " + b" ".join(str(i).encode() for i in state["ids"]) + b"\r\n"
            elif cmd.startswith(b"UID SEARCH UID "):
                reply = (
                    b"* SEARCH "
                    + b" ".join(str(i).encode() for i in state.get("outside", []))
                    + b"\r\n"
                )
            elif cmd.startswith(b"UID FETCH ") and b"FLAGS" in cmd:
                for uid in state["ids"]:
                    reply += b"* 1 FETCH (UID %d FLAGS (%s) RFC822.SIZE %d)\r\n" % (
                        uid,
                        state["flags"],
                        len(state.get("messages", {}).get(uid, state["message"])),
                    )
            elif b"BODY.PEEK[]" in cmd:
                state["reads"] += 1
                data = state.get("messages", {}).get(int(cmd.split()[2]), state["message"])
                reply = (
                    b"* 1 FETCH (UID %s BODY[]<0> {%d}\r\n" % (cmd.split()[2], len(data))
                    + data
                    + b")\r\n"
                )
                if int(cmd.split()[2]) == state.get("disconnect_uid"):
                    self.wfile.write(reply[: -len(data) // 2])
                    return
            elif cmd == b"LOGOUT":
                self.wfile.write(b"* BYE closing\r\n" + tag + b" OK done\r\n")
                return
            else:
                self.wfile.write(tag + b" BAD unsupported\r\n")
                return
            self.wfile.write(reply + tag + b" OK done\r\n")


@pytest.fixture
def stand(monkeypatch, mail_tls):
    msg = EmailMessage()
    msg["Message-ID"] = "<same@example.org>"
    msg["Subject"] = "Проект"
    msg.set_content("Проверьте документ.", charset="windows-1251")
    msg.add_attachment(b"fake", maintype="application", subtype="pdf", filename="тест.pdf")
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), FixtureIMAP) as server:
        server.state = dict(
            ids=[1, 2],
            epoch=10,
            flags=b"",
            reads=0,
            fail=False,
            message=msg.as_bytes(),
            port=server.server_address[1],
        )
        server.socket = mail_tls.wrap_socket(server.socket, server_side=True)
        connect = socket.create_connection
        monkeypatch.setattr(connector, "resolve", lambda host: "127.0.0.1")
        monkeypatch.setattr(
            socket,
            "create_connection",
            lambda addr, timeout: connect(server.server_address, timeout),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.state
        finally:
            server.shutdown()
            thread.join()


def test_parallel_mailboxes(stand, register):
    c = register[0]()
    boxes = [
        c.post(
            "/api/accounts", json=dict(host="imap.example.org", login=name, password="test-secret")
        ).json()
        for name in ("first", "second")
    ]
    stand["barrier"] = threading.Barrier(2)
    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(worker.tick) for _ in boxes]
        assert all(job.result(timeout=15) for job in jobs)
    assert not worker.tick()
    for box in boxes:
        rows = c.get("/api/mail/" + box).json()
        assert sorted(row["uid"] for row in rows) == [1, 2]
        assert all(row["account"] == box for row in rows)


def test_custom_exchange_preflight(register, monkeypatch, stand):
    c = register[0]()
    params = dict(exchange=True, login=r"CORP\demo", host=" IMAP.Example.org ", password="fixture")
    monkeypatch.setenv("IMAP_HOSTS", "imap.gmail.com")
    assert c.post("/api/accounts", json=params).status_code == 400
    monkeypatch.setenv("OPENMAIL_DESKTOP_CUSTOM_IMAP", "1")
    assert c.get("/api/me").json()["custom_imap"]
    stand["expired"] = True
    assert c.post("/api/accounts", json=params).status_code == 400
    assert not c.get("/api/me").json()["accounts"]
    stand["expired"] = False
    assert c.post("/api/accounts", json=params).is_success
    assert stand["selected"] == [b"EXAMINE INBOX"]
    box = c.get("/api/me").json()["accounts"][0]
    assert box["host"] == "imap.example.org" and box["login"] == params["login"]
    assert box["smtp"] is None and "secret" not in box


def test_custom_exchange_host_boundaries(monkeypatch):
    monkeypatch.setenv("OPENMAIL_DESKTOP_CUSTOM_IMAP", "1")
    monkeypatch.setenv("IMAP_HOSTS", "")
    for host in (
        "127.0.0.1",
        "localhost",
        "mail.example.org/owa",
        "https://mail.example.org",
        "mail.example.org:993",
        "bad..example.org",
        "outlook.office365.com",
    ):
        assert not connector.custom_host(host)
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *args, **kw: [(0, 0, 0, 0, ("10.0.0.2", 993))]
    )
    with pytest.raises(ValueError):
        connector.resolve("mail.example.org")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kw: [(0, 0, 0, 0, ("8.8.8.8", 993))])
    assert connector.resolve("mail.example.org") == "8.8.8.8"
    monkeypatch.delenv("OPENMAIL_DESKTOP_CUSTOM_IMAP")
    with pytest.raises(ValueError):
        connector.resolve("mail.example.org")


def test_provider_selection(register, monkeypatch):
    c = register[0]()
    params = dict(login=" Test@YA.RU ", password="test-secret")
    assert c.post("/api/accounts", json=params).status_code == 400
    monkeypatch.setenv("IMAP_HOSTS", "imap.yandex.ru,imap.mail.ru")
    assert c.post("/api/accounts", json=dict(params, host="imap.mail.ru")).status_code == 400
    assert c.post("/api/accounts", json=params).is_success
    box = c.get("/api/me").json()["accounts"][0]
    assert (box["host"], box["login"]) == ("imap.yandex.ru", "Test@YA.RU")
    assert connector.suggested_host("test@mail.ru.example.org") is None


def test_reconnect_after_interruption(stand, register, monkeypatch):
    from backend.main import app

    create, _ = register
    c, other = create(), create("other@example.org")
    path = "/api/reconnect"
    assert c.post(path).status_code == 404
    monkeypatch.setattr(app.state, "desktop", True, raising=False)
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    assert worker.tick()
    assert c.post(path).json() == {"queued": 0}
    mail = "/api/mail/" + box
    message = c.get(mail).json()[0]
    with engine.begin() as db:
        db.execute(accounts.update().values(due=0))
    stand["fail"] = True
    assert worker.tick()
    assert c.post(
        "/api/message/" + message["id"], json={"draft": "Без сети", "previous_draft": ""}
    ).is_success
    assert other.post(path).json() == {"queued": 0}
    assert c.post(path).json() == {"queued": 1}
    assert c.post(path).json() == {"queued": 0}
    stand["fail"] = False
    assert worker.tick()
    assert c.get(mail).json()[0]["draft"] == "Без сети"
    with engine.begin() as db:
        db.execute(accounts.update().values(due=0, last_sync=0, lease="active"))
    assert c.post(path).json() == {"queued": 0}
    stand["expired"] = True
    assert worker.tick()
    assert c.post(path).json() == {"queued": 0}
    assert not worker.tick()


def test_disconnect_mid_download_preserves_snapshot(stand, register):
    c = register[0]()
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    path = "/api/mail/" + box
    assert worker.tick()
    mid = c.get(path).json()[0]["id"]
    c.post("/api/message/" + mid, json={"draft": "Ответ", "previous_draft": ""}).raise_for_status()
    before = c.get(path).json()
    stand.update(ids=[1, 2, 3, 4], flags=b"\\Seen", disconnect_uid=4)
    with engine.begin() as db:
        db.execute(accounts.update().values(due=0))
    assert worker.tick()
    assert c.get(path).json() == before
    assert stand["reads"] == 4
    with engine.begin() as db:
        row = db.execute(select(accounts)).one()
        assert row.errors == 1 and row.lease is None and row.due > worker.now()
        db.execute(accounts.update().values(due=0))
    del stand["disconnect_uid"]
    assert worker.tick()
    after = c.get(path).json()
    assert sorted(m["uid"] for m in after) == [1, 2, 3, 4]
    assert all(not m["unread"] for m in after)
    assert next(m for m in after if m["id"] == mid)["draft"] == "Ответ"


def test_sync_over_tls(stand, register):
    c = register[0]()
    id = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()

    def sync(label=None):
        with engine.begin() as db:
            assert db.scalar(select(accounts.c.secret)) != "test-secret"
            db.execute(accounts.update().values(due=0))
        start = perf_counter()
        assert worker.tick()
        if label:
            print(f"{label}: {(perf_counter() - start) * 1000:.2f} ms")
        return c.get("/api/mail/" + id).json()

    first = sync("initial")
    assert len(first) == 2 and stand["reads"] == 2
    assert c.get("/api/me").json()["accounts"][0]["unread"] == 2
    assert first[0]["files"] == ["тест.pdf"]
    assert first[0]["analysis"]["task"] == "Проверьте документ."
    stand["flags"] = b"\\Seen"
    assert not sync("incremental")[0]["unread"] and stand["reads"] == 2
    assert c.get("/api/me").json()["accounts"][0]["unread"] == 0
    stand.update(fail=True, ids=[2])
    assert len(sync()) == 2
    with engine.connect() as db:
        assert db.scalar(select(accounts.c.errors)) == 1
    stand["fail"] = False
    assert len(sync()) == 1
    stand["epoch"] = 11
    assert sync()[0]["id"] not in [r["id"] for r in first]
    assert stand["reads"] == 3
    stand["ids"] = []
    assert sync() == []
    stand["expired"] = True
    sync()
    assert c.get("/api/me").json()["accounts"][0]["state"] == "Обновите пароль IMAP"
    assert not worker.tick()
    stand["expired"] = False
    assert c.post("/api/credential/" + id, json={"password": "replacement"}).is_success
    assert worker.tick()
    assert c.get("/api/me").json()["accounts"][0]["state"] == "Готово"


def test_arrivals_ignore_import_flags_and_uid_reset(stand, register):
    c = register[0]()
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()

    def sync():
        with engine.begin() as db:
            db.execute(accounts.update().values(due=0))
        assert worker.tick()
        account = c.get("/api/me").json()["accounts"][0]
        assert account["id"] == box
        return account["arrival"]

    stand["ids"] = list(range(1, 28))
    assert sync() == sync() == 0
    stand.update(flags=b"\\Seen", ids=[27, 28])
    assert sync() == 0
    stand["flags"] = b""
    assert sync() == 0
    stand["ids"] = [29, 30]
    assert sync() == sync() == 1
    stand.update(epoch=11, ids=[100])
    assert sync() == 1
    stand["ids"] = list(range(100, 128))
    assert sync() == 1
    assert sync() == 2


def test_folder_isolation(stand, register):
    c = register[0]()
    other = register[0]("other@example.org")
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    url = "/api/folders/" + box
    data = {"folder": "SENT", "enabled": True}
    assert other.post(url, json=data).status_code == 404
    assert c.post(url, json=dict(data, folder="INBOX")).status_code == 422
    assert worker.tick()
    assert stand["selected"] == [b"EXAMINE INBOX"]
    assert c.post(url, json=data).is_success
    assert worker.tick()
    assert stand["selected"][-1] == b'EXAMINE "Sent Items"'
    rows = c.get("/api/mail/" + box).json()
    assert len(rows) == 4
    assert len({(r["folder"], r["uid"]) for r in rows}) == 4
    assert all(not r["task"] and not r["analysis"]["reply"] for r in rows if r["folder"] == "SENT")
    assert c.get("/api/me").json()["accounts"][0]["unread"] == 2
    stand["folders"] = b'* LIST (\\All) "/" "All Mail"\r\n'
    assert c.post(url, json=dict(data, folder="ARCHIVE")).is_success
    assert worker.tick()
    assert c.get("/api/me").json()["accounts"][0]["folders"] == {
        "SENT": "missing",
        "ARCHIVE": "missing",
    }
    assert len(c.get("/api/mail/" + box).json()) == 4
    assert c.post(url, json=dict(data, enabled=False)).is_success
    assert worker.tick()
    assert c.get("/api/me").json()["accounts"][0]["folders"]["SENT"] == "off"


@pytest.mark.parametrize(
    "case", ["move", "different", "duplicate", "retry", "legacy", "batch", "copy", "reset"]
)
def test_archive_continuity(stand, register, case):
    c = register[0]()
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    stand.update(ids=[1], folders=b'* LIST (\\Archive) "/" "Archive"\r\n')
    archive = stand["archive"] = dict(stand, ids=[], epoch=20, flags=b"\\Seen")
    assert c.post("/api/folders/" + box, json=dict(folder="ARCHIVE", enabled=True)).is_success

    def sync():
        with engine.begin() as db:
            db.execute(accounts.update().values(due=0))
        assert worker.tick()
        return c.get("/api/mail/" + box).json()

    (original,) = sync()
    mid = original["id"]
    assert c.post("/api/message/" + mid, json=dict(task="принято", draft="Спасибо")).is_success
    note = dict(
        quote="Проверьте документ.", note="Проверить", kind="mine", due="2030-01-02", confirmed=True
    )
    assert c.post("/api/memory/confirm/" + mid, json=note).is_success
    if case == "legacy":
        with engine.begin() as db:
            db.execute(messages.update().values(mime_sha256=None))
        stand.update(ids=[], outside=[1])
        assert sync()[0]["draft"] == "Спасибо"
        stand.update(ids=[1], outside=[])
        assert sync()[0]["id"] == mid
        assert stand["reads"] == 2
    stand["ids"] = []
    archive["ids"] = [5]
    letters = "/api/letters/" + box
    if case == "copy":
        stand["ids"] = [1]
        assert len(sync()) == 2
        stand["ids"] = []
    if case == "reset":
        stand["epoch"] += 1
    if case == "batch":
        archive["ids"] = list(range(1, 27))
        archive["messages"] = {uid: stand["message"] + str(uid).encode() for uid in range(1, 26)}
        assert any(r["id"] == mid and r["draft"] == "Спасибо" for r in sync())
        assert any(r["id"] == mid and r["uid"] == 26 and r["draft"] == "Спасибо" for r in sync())
        return
    if case == "different":
        archive["message"] += b"\r\nchanged"
    if case == "duplicate":
        archive["ids"].append(6)
    if case == "retry":
        archive["fail"] = True
        assert sync()[0]["draft"] == "Спасибо"
        archive["fail"] = False
    rows = sync()
    if case in ("different", "duplicate", "copy", "reset"):
        assert len(rows) == len(archive["ids"])
        assert all(r["id"] != mid and not r["draft"] for r in rows)
        sync()
        (saved,) = c.get(letters).json()
        assert saved["delivery"] is None and saved["scheduled_at"] is None
        path = letters + "/" + saved["id"]
        draft = c.get(path).json()
        assert draft["content"]["html"] == "Спасибо"
        assert saved["recovered"] is True
        assert draft["content"]["subject"] == draft["recovered_subject"] == original["subject"]
        assert not any(draft["content"][k] for k in ("to", "cc", "bcc", "references"))
        assert not draft["files"]
        assert register[0]("other@example.org").get(path).status_code == 404
        edited = dict(draft["content"], subject="Новая тема")
        assert c.post(path, json=dict(content=edited, revision=1)).is_success
        assert c.get(path).json()["recovered_subject"] == original["subject"]
        return
    assert not c.get(letters).json()
    (moved,) = rows
    assert (moved["folder"], moved["id"], moved["uid"], moved["unread"]) == ("ARCHIVE", mid, 5, 0)
    assert moved["draft"] == "Спасибо" and moved["task"] == "принято"
    archive["ids"] = []
    stand["ids"] = [9]
    (back,) = sync()
    assert (back["folder"], back["id"], back["draft"], back["task"]) == (
        "INBOX",
        mid,
        "Спасибо",
        "принято",
    )
    assert c.get("/api/memory/" + box).json()[0]["due"] == note["due"]


@pytest.mark.parametrize("text", ["<b>Текст</b> &\nстрока", "&" * 12000])
def test_recover_deleted_reply(stand, register, text):
    from html import unescape

    c = register[0]()
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    stand.update(ids=[1, 2])
    assert worker.tick()
    mid = c.get("/api/mail/" + box).json()[0]["id"]
    assert c.post("/api/message/" + mid, json=dict(draft=text)).is_success
    stand["ids"] = []
    with engine.begin() as db:
        db.execute(accounts.update().values(due=0))
    assert worker.tick()
    path = "/api/letters/" + box
    rows = sorted(c.get(path).json(), key=lambda row: row["subject"])
    assert len(rows) == (2 if len(text) == 12000 else 1)
    restored = ""
    for row in rows:
        url = path + "/" + row["id"]
        content = c.get(url).json()["content"]
        assert "<b>" not in content["html"]
        restored += unescape(content["html"].replace("<br>", "\n"))
        assert c.post(url, json=dict(content=content, revision=1)).is_success
    assert restored == text


@pytest.mark.parametrize("duplicate", [False, True])
def test_bulk_archive(stand, register, duplicate):
    c = register[0]()
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    ids = list(range(1, 53))
    payloads = {i: stand["message"] + str(i).encode() for i in ids}
    stand.update(ids=ids, messages=payloads, folders=b'* LIST (\\Archive) "/" "Archive"\r\n')
    archive = stand["archive"] = dict(stand, ids=[], messages={}, epoch=30, reads=0)
    assert c.post("/api/folders/" + box, json=dict(folder="ARCHIVE", enabled=True)).is_success

    def sync():
        with engine.begin() as db:
            db.execute(accounts.update().values(due=0))
        assert worker.tick()
        return {r["uid"]: r for r in c.get("/api/mail/" + box).json()}

    for _ in range(3):
        before = sync()
    assert len(before) == 52
    for i in (1, 27, 52):
        assert c.post("/api/message/" + before[i]["id"], json=dict(draft=str(i))).is_success
    stand["ids"] = []
    archive["messages"] = {100 + i: payloads[i] for i in ids}
    if duplicate:
        archive["messages"][153] = payloads[1]
    archive["ids"] = list(archive["messages"])
    assert sync()[1]["draft"] == "1"
    assert c.post("/api/message/" + before[27]["id"], json=dict(draft="updated")).is_success
    assert sync()[27]["draft"] == "updated"
    moved = sync()
    assert moved[127]["draft"] == "updated" and moved[152]["draft"] == "52"
    if duplicate:
        moved = sync()
        assert not moved[101]["draft"] and not moved[153]["draft"]
        path = "/api/letters/" + box
        (saved,) = c.get(path).json()
        assert c.get(path + "/" + saved["id"]).json()["content"]["html"] == "1"
    else:
        assert archive["reads"] == 52
        assert moved[101]["draft"] == "1"
        assert all(moved[i + 100]["id"] == before[i]["id"] for i in ids)
        archive["ids"] = []
        stand["ids"] = [i + 200 for i in ids]
        stand["messages"] = {200 + i: payloads[i] for i in ids}
        for _ in range(3):
            back = sync()
        assert back[227]["draft"] == "updated"
        assert c.get("/api/me").json()["accounts"][0]["arrival"] == 0
        assert all(back[i + 200]["id"] == before[i]["id"] for i in ids)


def test_bulk_return_during_archive_disconnect(stand, register):
    c = register[0]()
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    ids = list(range(1, 53))
    payloads = {i: stand["message"] + str(i).encode() for i in ids}
    stand.update(ids=[], folders=b'* LIST (\\Archive) "/" "Archive"\r\n')
    archive = stand["archive"] = dict(stand, ids=ids, messages=payloads, epoch=30)
    assert c.post("/api/folders/" + box, json=dict(folder="ARCHIVE", enabled=True)).is_success

    def sync():
        with engine.begin() as db:
            db.execute(accounts.update().where(accounts.c.id == box).values(due=0))
        assert worker.tick()

    def rows():
        return {r["uid"]: r for r in c.get("/api/mail/" + box).json()}

    for _ in range(3):
        sync()
    before = rows()
    for uid in ids:
        assert c.post("/api/message/" + before[uid]["id"], json=dict(draft=str(uid))).is_success
    archive["ids"] = []
    stand.update(ids=[100 + i for i in ids] + [200], messages={100 + i: payloads[i] for i in ids})
    sync()
    started, resume = threading.Event(), threading.Event()
    archive.update(fail=True, gate=(started, resume))
    with ThreadPoolExecutor(1) as pool:
        tick = pool.submit(sync)
        try:
            assert started.wait(timeout=8)
            path = "/api/message/" + before[27]["id"]
            assert c.post(path, json=dict(draft="Последняя правка", previous_draft="27")).is_success
            assert (
                c.post(path, json=dict(draft="Старая вкладка", previous_draft="27")).status_code
                == 409
            )
        finally:
            resume.set()
        tick.result()
    del archive["gate"]
    sync()
    interrupted = rows()
    assert 200 in interrupted and interrupted[27]["draft"] == "Последняя правка"
    assert len(interrupted) == 53
    archive["fail"] = False
    # Resume in a fresh interpreter with only the test database and loopback IMAP.
    with engine.begin() as db:
        db.execute(accounts.update().where(accounts.c.id == box).values(due=0))
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import socket, sys
from backend import connector, worker
connect = socket.create_connection
connector.resolve = lambda host: "127.0.0.1"
socket.create_connection = lambda addr, timeout: connect(("127.0.0.1", int(sys.argv[1])), timeout)
assert worker.tick()
""",
            str(stand["port"]),
        ],
        check=True,
        timeout=30,
    )
    assert all(r["folder"] == "INBOX" for r in rows().values())
    sync()
    after = rows()
    assert len(after) == 53
    assert all(after[100 + i]["id"] == before[i]["id"] for i in ids)
    assert [after[100 + i]["draft"] for i in ids] == [
        "Последняя правка" if i == 27 else str(i) for i in ids
    ]
    assert not c.get("/api/letters/" + box).json()
    assert stand["reads"] == 53


@pytest.mark.parametrize("missing", [False, True])
def test_archive_copy_after_disconnect(stand, register, missing):
    c = register[0]()
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    stand.update(ids=[], folders=b'* LIST (\\Archive) "/" "Archive"\r\n')
    archive = stand["archive"] = dict(stand, ids=[7], epoch=30)
    assert c.post("/api/folders/" + box, json=dict(folder="ARCHIVE", enabled=True)).is_success

    def sync():
        with engine.begin() as db:
            db.execute(accounts.update().where(accounts.c.id == box).values(due=0))
        assert worker.tick()
        return c.get("/api/mail/" + box).json()

    (original,) = sync()
    assert c.post("/api/message/" + original["id"], json=dict(draft="Ответ")).is_success
    stand["ids"] = [42]
    archive["fail"] = True
    assert len(sync()) == 1
    if missing:
        stand["folders"] = b'* LIST (\\All) "/" "All Mail"\r\n'
    archive["fail"] = False
    sync()
    rows = sync()
    assert len(rows) == 2
    assert {r["folder"]: r["draft"] for r in rows} == {"ARCHIVE": "Ответ", "INBOX": None}
    assert not c.get("/api/letters/" + box).json()


def test_draft_conflict(register):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    message = c.get("/api/mail/" + box).json()[0]
    url = "/api/message/" + message["id"]
    change = dict(previous_draft=message["draft"] or "", draft="Первая вкладка")
    assert c.post(url, json=change).is_success
    assert c.post(url, json=change).is_success
    assert c.post(url, json=dict(change, draft="Вторая вкладка")).status_code == 409
    assert c.get("/api/mail/" + box).json()[0]["draft"] == change["draft"]
    assert c.post(url, json=dict(previous_draft=change["draft"], draft="")).is_success


def test_imap_to_draft(stand, register, monkeypatch):
    import json

    from backend import intelligence

    c = register[0]()
    demo = c.post("/api/accounts", json={"demo": True}).json()
    account = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    assert worker.tick()
    source = c.get("/api/mail/" + account).json()[0]
    assert source["task"] == "предложено"
    assert not any(m["id"] == source["id"] for m in c.get("/api/mail/" + demo).json())
    monkeypatch.setenv("AI_BASE", "https://fixture.invalid/v1")
    monkeypatch.setenv("AI_MODEL", "synthetic")
    calls = []
    result = {
        "summary": "Отправитель просит проверить документ.",
        "quote": "Проверьте документ.",
        "reply": "Какой раздел проверить?",
    }

    def respond(url, **kwargs):
        calls.append(kwargs["json"])
        return intelligence.httpx.Response(
            200,
            request=intelligence.httpx.Request("POST", url),
            json={"choices": [{"message": {"content": json.dumps(result)}}]},
        )

    monkeypatch.setattr(intelligence.httpx, "post", respond)
    prompt = intelligence.provider() | dict(style="Уточнение", instructions="", consent=True)
    response = c.post("/api/infer/" + source["id"], json=prompt)
    assert response.json()["reply"] == result["reply"]
    assert json.loads(calls[0]["messages"][1]["content"])["body"] == source["body"]
    assert c.post(
        "/api/message/" + source["id"], json={"task": "принято", "draft": result["reply"]}
    ).is_success
    c.post("/api/logout")
    assert c.post(
        "/api/auth",
        json=dict(action="login", email="one@example.org", password="synthetic-testing"),
    ).is_success
    saved = next(m for m in c.get("/api/mail/" + account).json() if m["id"] == source["id"])
    assert saved["analysis"]["ai"]["quote"] in saved["body"]
    assert saved["draft"] == result["reply"] and saved["task"] == "принято"
    assert len(calls) == 1
    stand.update(ids=[], outside=[1, 2])
    with engine.begin() as db:
        db.execute(accounts.update().values(due=0))
    assert worker.tick()
    retained = c.get("/api/mail/" + account).json()
    assert len(retained) == 1 and retained[0]["draft"] == result["reply"]
    stand["outside"] = []
    with engine.begin() as db:
        db.execute(accounts.update().values(due=0))
    assert worker.tick()
    assert c.get("/api/mail/" + account).json() == []


def test_read_attachment_rechecks_source(stand, register, monkeypatch):
    from backend import sandbox
    from backend.documents import extract

    msg = EmailMessage()
    msg.set_content("План во вложении.")
    msg.add_attachment(
        "План встречи".encode(), maintype="text", subtype="plain", filename="план.txt"
    )
    stand.update(ids=[1], message=msg.as_bytes())
    c = register[0]()
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login="test", password="test-secret")
    ).json()
    assert worker.tick()
    mid = c.get("/api/mail/" + box).json()[0]["id"]
    path = "/api/documents/" + mid
    monkeypatch.setattr(sandbox, "request", extract)
    assert c.post(path + "/0").is_success
    assert c.get(path).json()[0]["text"] == "План встречи"
    assert stand["reads"] == 2
    assert c.post(path + "/0").is_success and stand["reads"] == 2
    c.post(path + "/0/remove")
    assert c.post(path + "/0/preview").json()["text"] == "План встречи"
    assert c.get(path).json() == []
    stand["epoch"] += 1
    assert c.post(path + "/0/preview").status_code == 409
    assert c.post(path + "/0").status_code == 409
    assert c.get(path).json() == [] and stand["reads"] == 3
