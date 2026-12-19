import base64
import smtplib
import socket
import socketserver
import ssl
import threading
from email import policy
from email.parser import BytesParser

import pytest

from backend import compose, delivery
from backend.db import accounts, engine


@pytest.mark.parametrize("port,offer_tls", [(587, True), (587, False), (465, True)])
def test_custom_smtp_transport(monkeypatch, mail_tls, port, offer_tls):
    seen = []

    class Sink(socketserver.BaseRequestHandler):
        def handle(self):
            sock = self.request
            sock.settimeout(4)
            if port == 587:
                sock.sendall(b"220 Hello\r\n")
                with sock.makefile("rb") as stream:
                    assert stream.readline().lower().startswith(b"ehlo ")
                    if not offer_tls:
                        sock.sendall(b"250-smtp.example.org\r\n250 AUTH PLAIN\r\n")
                        seen.append(stream.readline())
                        return
                    sock.sendall(b"250-smtp.example.org\r\n250 STARTTLS\r\n")
                    assert stream.readline().strip().upper() == b"STARTTLS"
                    sock.sendall(b"220 Ready\r\n")
            with mail_tls.wrap_socket(sock, server_side=True) as tls, tls.makefile("rb") as stream:
                if port == 465:
                    tls.sendall(b"220 Hello\r\n")
                assert stream.readline().lower().startswith(b"ehlo ")
                tls.sendall(b"250-smtp.example.org\r\n250 AUTH PLAIN\r\n")
                seen.append(base64.b64decode(stream.readline().split()[-1]))
                tls.sendall(b"235 OK\r\n")

    monkeypatch.setenv("SMTP_HOSTS", "smtp.example.org")
    with socketserver.TCPServer(("127.0.0.1", 0), Sink) as sink:
        sink.timeout = 5
        connect = socket.create_connection
        monkeypatch.setattr(delivery, "public_address", lambda host, port: "127.0.0.1")
        monkeypatch.setattr(
            socket, "create_connection", lambda addr, timeout: connect(sink.server_address, timeout)
        )
        thread = threading.Thread(target=sink.handle_request, daemon=True)
        thread.start()
        if offer_tls:
            delivery.custom_login("smtp.example.org", port, "demo", "fixture").close()
        else:
            with pytest.raises(smtplib.SMTPNotSupportedError):
                delivery.custom_login("smtp.example.org", port, "demo", "fixture")
        thread.join(timeout=6)
    assert seen == ([b"\0demo\0fixture"] if offer_tls else [b""])


def test_smtp_tls_loopback(register, monkeypatch, mail_tls):
    captured = []

    class Sink(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(4)
            self.wfile.write(b"220 smtp.example.org\r\n")
            assert self.rfile.readline().lower().startswith(b"ehlo ")
            self.wfile.write(b"250-smtp.example.org\r\n250 AUTH PLAIN\r\n")
            auth = self.rfile.readline().split()
            assert auth[:2] == [b"AUTH", b"PLAIN"]
            assert base64.b64decode(auth[2]) == b"\0me@example.org\0test-only"
            self.wfile.write(b"235 OK\r\n")
            for command in [b"mail from:<me@example.org>", b"rcpt to:<friend@example.org>"]:
                assert self.rfile.readline().strip().lower() == command
                self.wfile.write(b"250 OK\r\n")
            assert self.rfile.readline().strip().lower() == b"data"
            self.wfile.write(b"354 Go\r\n")
            while line := self.rfile.readline():
                if line == b".\r\n":
                    self.wfile.write(b"250 accepted\r\n")
                    return
                captured.append(line)

    c = register[0]()
    monkeypatch.setitem(delivery.SERVERS, "imap.example.org", "smtp.example.org")
    box = c.post(
        "/api/accounts",
        json=dict(host="imap.example.org", login="me@example.org", password="test-only"),
    ).json()
    base = "/api/letters/" + box
    uid = c.post(
        base + "/new", json=dict(revision=0, content=dict(bcc="friend@example.org", html="Тест"))
    ).json()["id"]
    with socketserver.TCPServer(("127.0.0.1", 0), Sink) as sink:
        sink.socket = mail_tls.wrap_socket(sink.socket, server_side=True)
        connect = socket.create_connection

        def local(addr, timeout, source_address=None):
            assert addr == ("smtp.example.org", 465)
            return connect(sink.server_address, timeout)

        monkeypatch.setattr(socket, "create_connection", local)
        sink.timeout = 5
        worker = threading.Thread(target=sink.handle_request, daemon=True)
        worker.start()
        clock = compose.now()
        monkeypatch.setattr(compose, "now", lambda: clock)
        result = c.post(
            f"{base}/{uid}/send",
            json=dict(confirmed=True, revision=1, smtp="smtp.example.org", grace=True),
        )
        assert result.json() == {"delivery": "scheduled", "scheduled_at": clock + 15}
        assert not compose.dispatch_due()
        clock += 15
        assert compose.dispatch_due()
        worker.join(timeout=6)
    assert c.get(f"{base}/{uid}").json()["delivery"] == "accepted"
    assert b"friend@example.org" not in b"".join(captured)
    msg = BytesParser(policy=policy.default).parsebytes(b"".join(captured))
    assert msg.get_body(("plain",)).get_content().strip() == "Тест"


@pytest.fixture
def submission(register, monkeypatch):
    create, _ = register
    c, other = create(), create("second@example.org")
    monkeypatch.setenv("IMAP_HOSTS", "imap.yandex.ru")
    box = c.post(
        "/api/accounts",
        json=dict(host="imap.yandex.ru", login="me@example.org", password="test-only"),
    ).json()
    base = "/api/letters/" + box
    draft = dict(
        revision=0,
        content=dict(
            to="one@example.org",
            cc="two@example.org",
            bcc="private@example.org",
            subject="Привет",
            html="<b>Текст</b>",
        ),
        files=[dict(name="plan.txt", data="YWJj")],
    )
    uid = c.post(base + "/new", json=draft).json()["id"]
    path = base + "/" + uid
    calls = []

    class Fake:
        reject = False
        disconnect = False

        def __init__(self, host, port, **kw):
            assert (host, port) == ("smtp.yandex.ru", 465)
            assert kw["context"].check_hostname and kw["context"].verify_mode == ssl.CERT_REQUIRED
            calls.append("connect")

        def login(self, login, password):
            assert (login, password) == ("me@example.org", "test-only")

        def mail(self, sender):
            assert sender == "me@example.org"
            return 250, b""

        def rcpt(self, address):
            calls.append(address)
            return (550 if self.reject and address == "two@example.org" else 250), b""

        def data(self, data):
            calls.append(data)
            assert c.get(path).json()["delivery"] == "sending"
            if self.disconnect:
                raise smtplib.SMTPServerDisconnected()
            return 250, b""

        def close(self):
            calls.append("close")

    monkeypatch.setattr(delivery.smtplib, "SMTP_SSL", Fake)
    return c, other, path, dict(revision=1, confirmed=True, smtp="smtp.yandex.ru"), Fake, calls


def test_scheduled_cancellation_and_revisions(submission, monkeypatch):
    c, other, path, body, _, calls = submission
    clock = 1_900_000_000
    monkeypatch.setattr(compose, "now", lambda: clock)
    for due in (clock - 1, clock + 14, clock + 366 * 86400):
        assert c.post(path + "/send", json=body | dict(scheduled_at=due)).status_code == 422
    assert c.post(path + "/send", json=body | dict(grace=True)).json() == dict(
        delivery="scheduled", scheduled_at=clock + 15
    )
    assert c.post(path + "/delete?revision=2").status_code == 409
    assert c.post(path, json=dict(revision=2, content=dict(html="changed"))).status_code == 409
    assert c.post(path + "/send", json=body | dict(revision=2)).status_code == 409
    assert other.post(path + "/cancel", json=dict(revision=2)).status_code == 409
    assert c.post(path + "/cancel", json=dict(revision=1)).status_code == 409
    clock += 14
    assert not compose.dispatch_due()
    assert c.post(path + "/cancel", json=dict(revision=2)).json() == {"revision": 3}
    clock += 2
    assert not compose.dispatch_due() and not calls
    draft = c.get(path).json()
    assert draft["delivery"] is None and draft["scheduled_at"] is None
    assert draft["files"][0]["data"] == "YWJj"


@pytest.mark.parametrize("scenario", ["accepted", "unknown", "expired", "changed"])
def test_dispatch_due_once(submission, monkeypatch, scenario):
    c, _, path, body, fake, calls = submission
    clock = 1_900_000_000
    monkeypatch.setattr(compose, "now", lambda: clock)
    due = clock + 3600
    assert c.post(path + "/send", json=body | dict(scheduled_at=due)).is_success
    clock = due - 1
    assert not compose.dispatch_due() and not calls
    clock = due
    if scenario == "expired":
        clock += 901
    if scenario == "changed":
        with engine.begin() as db:
            db.execute(accounts.update().values(login="other@example.org"))
    fake.disconnect = scenario == "unknown"
    original = compose.submit

    def submit(*args):
        assert not compose.dispatch_due()
        assert c.post(path + "/cancel", json={"revision": 2}).status_code == 409
        return original(*args)

    monkeypatch.setattr(compose, "submit", submit)
    assert compose.dispatch_due()
    assert not compose.dispatch_due()
    row = c.get(path).json()
    if scenario in ("changed", "expired"):
        assert row["delivery"] == "failed" and not calls
    else:
        assert row["delivery"] == scenario and calls.count("connect") == 1
        assert c.post(path + "/send", json=body | dict(revision=row["revision"])).status_code == 409


def test_confirmation_scope_and_envelope(submission):
    c, other, path, body, _, calls = submission
    send = path + "/send"
    assert other.post(send, json=body).status_code == 404
    assert c.post(send, json=body | dict(confirmed=False)).status_code == 400
    assert c.post(send, json=body | dict(confirmed="true")).status_code == 422
    assert c.post(send, json=body | dict(revision=2)).status_code == 409
    assert c.post(send, json=body | dict(smtp="smtp.example.org")).status_code == 403
    assert not calls
    assert c.post(send, json=body).json() == {"delivery": "accepted"}
    assert calls[:4] == ["connect", "one@example.org", "two@example.org", "private@example.org"]
    msg = BytesParser(policy=policy.default).parsebytes(calls[4])
    assert msg["From"] == "me@example.org" and msg["Date"] and msg["Message-ID"]
    assert "Bcc" not in msg and "X-Unsent" not in msg and b"private@example.org" not in calls[4]
    assert next(msg.iter_attachments()).get_payload(decode=True) == b"abc"
    assert c.post(send, json=body).status_code == 409
    assert c.post(send, json=body | dict(revision=2)).status_code == 409
    assert c.post(path, json=dict(revision=2, content=dict(html="changed"))).status_code == 409
    assert calls.count("connect") == 1


def test_partial_rejection_retry_and_uncertain_data(submission):
    c, _, path, body, fake, calls = submission
    fake.reject = True
    assert c.post(path + "/send", json=body).json() == {"delivery": "failed"}
    assert not any(isinstance(v, bytes) for v in calls)
    assert c.post(path + "/send", json=body).status_code == 409
    fake.reject = False
    fake.disconnect = True
    assert c.post(path + "/send", json=body | dict(revision=2)).json() == {"delivery": "unknown"}
    assert c.post(path + "/send", json=body | dict(revision=3)).status_code == 409
    assert calls.count("connect") == 2


def test_oauth_not_submitted(submission):
    c, _, path, body, _, calls = submission
    with engine.begin() as db:
        db.execute(accounts.update().values(oauth="google"))
    assert c.post(path + "/send", json=body).status_code == 403
    assert not calls


@pytest.mark.parametrize("port", [465, 587])
def test_custom_smtp_uses_separate_secret(register, monkeypatch, port):
    c, other = register[0](), register[0]("other@example.org")
    box = c.post(
        "/api/accounts", json=dict(host="imap.example.org", login=r"CORP\demo", password="inbox")
    ).json()
    url = f"/api/smtp/{box}"
    config = dict(
        host="smtp.example.org",
        port=port,
        login="outgoing",
        sender="from@example.org",
        password="separate-fixture",
    )
    monkeypatch.setenv("SMTP_HOSTS", "")
    assert c.post(url, json=config).status_code == 400
    monkeypatch.setenv("SMTP_HOSTS", "smtp.example.org")
    assert other.post(url, json=config).status_code == 404
    calls = []

    class Client:
        def __init__(self, host, selected, **kw):
            assert (host, selected) == ("smtp.example.org", port)
            calls.append("connect")

        def starttls(self, context):
            assert context.check_hostname
            calls.append("tls")

        def login(self, login, password):
            assert (login, password) == ("outgoing", "separate-fixture")
            calls.append("login")

        def mail(self, sender):
            assert sender == "from@example.org"
            return 250, b""

        def rcpt(self, recipient):
            return 250, b""

        def data(self, data):
            calls.append("data")
            return 250, b""

        def close(self):
            pass

    monkeypatch.setattr(delivery, "CustomSMTP", Client)
    assert c.post(url, json=config).is_success
    assert calls == (["connect", "tls", "login"] if port == 587 else ["connect", "login"])
    assert "separate-fixture" not in c.get("/api/export").text
    box_info = c.get("/api/me").json()["accounts"][0]
    assert "smtp_secret" not in box_info
    path = f"/api/letters/{box}/"
    uid = c.post(
        path + "new", json=dict(revision=0, content=dict(to="one@example.org", html="hi"))
    ).json()["id"]
    confirm = dict(confirmed=True, revision=1, smtp=box_info["smtp"])
    assert c.post(path + uid + "/send", json=confirm).json() == {"delivery": "accepted"}
    assert calls.count("data") == 1
    assert c.post(url, json=None).is_success
    assert c.get("/api/me").json()["accounts"][0]["smtp"] is None
