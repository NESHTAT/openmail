import base64
import hashlib
from contextlib import nullcontext
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser

from backend.attachments import DEMO_SCAN


def test_prepare_verified_reply_and_forward(register, monkeypatch):
    from backend import compose
    from backend.db import accounts, engine, messages

    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json=dict(demo=True)).json()
    source = c.get("/api/mail/" + box).json()[0]
    path = f"/api/letters/{box}/prepare/{source['id']}?mode="
    msg = EmailMessage()
    msg["From"] = "sender@example.org"
    msg["Message-ID"] = "<parent@example.org>"
    msg["References"] = "<root@example.org>"
    msg["Reply-To"] = "team@example.org"
    msg["To"] = '"Last, First" <one@example.org>, me@example.org'
    msg["Cc"] = "TEAM@example.org, ONE@example.org, two@example.org"
    msg["Bcc"] = "hidden@example.org"
    msg.set_content("Plain")
    msg.add_alternative(
        '<b onclick="bad()">Plan</b><img src="https://example.org/track"><script>bad()</script>',
        subtype="html",
    )
    msg.add_attachment(b"abc", maintype="application", subtype="octet-stream", filename="plan.csv")
    raw = msg.as_bytes()
    with engine.begin() as db:
        db.execute(
            accounts.update()
            .where(accounts.c.id == box)
            .values(host="imap.example.org", login="ME@example.org")
        )
        db.execute(
            messages.update()
            .where(messages.c.id == source["id"])
            .values(
                files=["plan.csv"], subject="Re: Plan", mime_sha256=hashlib.sha256(raw).hexdigest()
            )
        )

    class Fake:
        def inbox(self, folder):
            assert folder == "INBOX"
            return nullcontext((None, "1"))

        def fetch(self, client, uid):
            assert uid == 1
            return raw

    monkeypatch.setattr(compose, "mailbox", lambda row: Fake())
    assert other.post(path + "forward").status_code == 404
    assert c.post(path.replace(box, "wrong") + "all").status_code == 404
    reply = c.post(path + "reply").json()
    assert reply["content"]["to"] == "team@example.org"
    assert not reply["content"]["cc"] and not reply["files"]
    base = "/api/letters/" + box
    reply_id = c.post(base + "/new", json=reply).json()["id"]
    eml = BytesParser(policy=policy.default).parsebytes(
        c.get(f"{base}/{reply_id}/draft.eml?revision=1").content
    )
    assert eml["In-Reply-To"] == "<parent@example.org>"
    assert eml["References"] == "<root@example.org> <parent@example.org>"
    everyone = c.post(path + "all").json()["content"]
    assert everyone["subject"] == "Re: Plan"
    assert everyone["cc"] == "one@example.org, two@example.org"
    assert not everyone["bcc"] and "hidden@example.org" not in str(everyone)
    assert "<b>Plan</b>" in everyone["html"]
    assert "bad" not in everyone["html"] and "track" not in everyone["html"]
    forward = c.post(path + "forward").json()
    assert not any(forward["content"][k] for k in ("to", "cc", "bcc"))
    assert forward["content"]["subject"] == "Fwd: Re: Plan"
    assert not forward["content"]["references"]
    uid = c.post(base + "/new", json=forward).json()["id"]
    result = BytesParser(policy=policy.default).parsebytes(
        c.get(f"{base}/{uid}/draft.eml?revision=1").content
    )
    assert next(result.iter_attachments()).get_payload(decode=True) == b"abc"
    raw += b"changed"
    assert c.post(path + "forward").status_code == 409
    fallback = c.post(path + "forward&text_only=true").json()
    assert not fallback["files"] and source["body"] in fallback["content"]["html"]


def test_standalone_draft_scope_version_export_and_delete(register):
    create, _ = register
    c, other = create(), create("other@example.org")
    box = c.post("/api/accounts", json=dict(demo=True)).json()
    path = "/api/letters/" + box
    body = dict(
        revision=0,
        content=dict(subject="Запрос", html="<b>Текст</b>"),
        files=[dict(name="счёт.txt", data="YWJj")],
    )
    assert other.post(path + "/new", json=body).status_code == 404
    uid = c.post(path + "/new", json=body).json()["id"]
    item = path + "/" + uid
    assert other.get(path).json() == []
    assert other.get(item).status_code == 404
    assert other.get(item + "/draft.eml?revision=1").status_code == 404
    edit = dict(revision=1, content=dict(subject="Новая тема", html="Правка"))
    assert other.post(item, json=edit).status_code == 409
    assert other.post(item + "/delete?revision=1").status_code == 409
    assert c.post(item, json=edit).json()["revision"] == 2
    assert c.post(item, json=edit).status_code == 409
    assert c.post(item + "/delete?revision=1").status_code == 409
    assert c.get(item + "/draft.eml?revision=1").status_code == 409
    assert c.get(path).json()[0]["subject"] == "Новая тема"
    saved = c.get(item).json()
    assert saved["files"][0]["data"] == "YWJj"
    assert c.get("/api/export").json()["accounts"][0]["letters"] == [saved]
    assert c.post(item + "/delete?revision=2").is_success
    assert c.get(item).status_code == 404


def test_eml_format_and_limits(register):
    c = register[0]()
    box = c.post("/api/accounts", json=dict(demo=True)).json()
    path = "/api/letters/" + box
    content = dict(
        to="a@example.org; b@example.org",
        cc="c@example.org",
        bcc="d@example.org",
        subject="Обсуждение",
        html='<b onclick="bad()">Привет</b><a href="https://example.org">Сайт</a><script>bad()</script><img src="https://remote.invalid"><a href="javascript:bad()">X</a><table><tr><td>Итого</td></tr></table>',
    )
    raw = b"\xff\xd8\xfftest"
    files = [
        dict(name=DEMO_SCAN, image="jpeg", data=base64.b64encode(raw).decode()),
        dict(name="смета.txt", data="YWJj"),
    ]
    data = dict(revision=0, content=content, files=files)
    for bad in [
        dict(content=content | dict(subject="x\r\nBcc: other")),
        dict(files=files * 6),
        dict(files=[dict(name="a", data="?")]),
        dict(files=[dict(name="a", image="png", data="YWJj")]),
        dict(files=[dict(name="a", data="AAAA" * 1750000)]),
    ]:
        assert c.post(path + "/new", json=data | bad).status_code == 422
    uid = c.post(path + "/new", json=data).json()["id"]
    item = path + "/" + uid
    response = c.get(item + "/draft.eml?revision=1")
    msg = BytesParser(policy=policy.default).parsebytes(response.content)
    assert msg["X-Unsent"] == "1" and msg["Subject"] == content["subject"]
    assert (
        len(msg["To"].addresses) == 2
        and msg["Cc"] == content["cc"]
        and msg["Bcc"] == content["bcc"]
    )
    assert "Привет" in msg.get_body(("plain",)).get_content()
    html = msg.get_body(("html",)).get_content()
    assert all(
        value in html
        for value in ("<b>Привет</b>", "https://example.org", "<table", "Итого", "cid:")
    )
    assert not any(
        value in html for value in ("javascript:", "remote.invalid", "onclick", "<script")
    )
    image = next(part for part in msg.walk() if part.get_content_type() == "image/jpeg")
    assert image["Content-ID"][1:-1] in html and image.get_payload(decode=True) == raw
    file = next(msg.iter_attachments())
    assert file.get_filename() == "смета.txt" and file.get_payload(decode=True) == b"abc"
    assert c.post(item, json=dict(revision=1, content=dict(to="недописанный", html=""))).is_success
    assert c.get(item + "/draft.eml?revision=2").status_code == 422
