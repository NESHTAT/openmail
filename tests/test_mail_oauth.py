import base64
import hashlib
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from sqlalchemy import select

from backend import connector, mail_oauth, worker
from backend.db import accounts, engine


@pytest.mark.parametrize("provider,domain", [("google", "gmail.com"), ("microsoft", "outlook.com")])
def test_oauth(register, monkeypatch, provider, domain):
    create, _ = register
    c, other = create(), create("other@example.org")
    host, _, endpoint, _ = mail_oauth.SERVICES[provider]
    monkeypatch.setenv("IMAP_HOSTS", host)
    monkeypatch.setenv(provider.upper() + "_OAUTH_CLIENT_ID", "fixture")
    monkeypatch.setenv(provider.upper() + "_OAUTH_CLIENT_SECRET", "fixture-secret")
    login = "reader@" + domain
    start = "https://testserver/api/oauth/start"
    finish = "https://testserver/api/oauth/finish"

    def begin(ref=None):
        response = c.post(start, json=dict(provider=provider, login=login, reconnect=ref))
        assert response.status_code == 200, response.text
        assert "fixture-secret" not in response.text
        params = parse_qs(urlsplit(response.json()["url"]).query)
        assert params["redirect_uri"] == ["https://testserver/oauth/" + provider]
        return params["code_challenge"][0], dict(
            provider=provider, state=params["state"][0], code="fixture"
        )

    challenge, body = begin()
    assert other.post(finish, json=body).status_code == 400

    def exchange(url, data, **kwargs):
        assert url == endpoint
        if data["grant_type"] == "authorization_code":
            digest = hashlib.sha256(data["code_verifier"].encode()).digest()
            assert base64.urlsafe_b64encode(digest).decode().rstrip("=") == challenge
            refresh = "initial-token"
        elif data["refresh_token"] == "initial-token":
            refresh = "rotated-token"
        else:
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json=dict(access_token="temporary", token_type="Bearer", refresh_token=refresh),
        )

    monkeypatch.setattr(httpx, "post", exchange)
    pinned = MagicMock()
    monkeypatch.setattr(connector, "Pinned", pinned)
    imap = pinned.return_value.__enter__.return_value
    imap.authenticate.return_value = ("OK", [])
    imap.select.return_value = ("OK", [])
    imap.response.return_value = ("UIDVALIDITY", [b"1"])
    result = c.post(finish, json=body)
    assert result.status_code == 200, result.text
    ref = result.json()
    imap.select.assert_called_once_with("INBOX", readonly=True)
    method, callback = imap.authenticate.call_args.args
    assert method == "XOAUTH2"
    assert callback(b"") == f"user={login}\x01auth=Bearer temporary\x01\x01".encode()
    assert c.post(finish, json=body).status_code == 400
    assert c.post("/api/credential/" + ref, json={"password": "test"}).status_code == 400
    with engine.connect() as db:
        row = db.execute(select(accounts)).one()
    assert "initial-token" not in row.secret
    mail_oauth.mailbox(row)
    assert worker.tick()
    assert c.get("/api/me").json()["accounts"][0]["state"] == "Повторите вход"
    challenge, body = begin(ref)
    assert c.post(finish, json=body).json() == ref
    assert "initial-token" not in c.get("/api/export").text
