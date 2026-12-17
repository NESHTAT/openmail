import base64
from email import policy
from email.parser import BytesParser

from backend.attachments import DEMO_SCAN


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
