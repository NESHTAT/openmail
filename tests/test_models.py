import secrets

import httpx
from sqlalchemy import select

from backend.db import engine, models


def test_model_lifecycle(register, monkeypatch):
    create, _ = register
    c, other = create(), create("second@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    calls = []

    def fake(url, **kwargs):
        calls.append((url, kwargs["headers"]["Authorization"], kwargs["json"]["messages"]))
        return httpx.Response(
            401 if kwargs["headers"]["Authorization"] == "Bearer rejected-key" else 200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "OK"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake)
    key = secrets.token_urlsafe(32)
    body = dict(provider="Groq", model="openai/gpt-oss-120b", key=key)
    assert c.post("/api/models", json=body).status_code == 422
    body["consent"] = True
    assert c.post("/api/models", json=body | {"base": "https://other.invalid"}).status_code == 422
    assert not calls
    ref = c.post("/api/models", json=body).json()["id"]
    assert calls == [
        (
            "https://api.groq.com/openai/v1/chat/completions",
            "Bearer " + key,
            [{"role": "user", "content": "Reply only with OK."}],
        )
    ]
    with engine.connect() as db:
        encrypted = db.scalar(select(models.c.secret))
        assert encrypted and key not in encrypted
    for path in ("/api/models", "/api/me", "/api/export"):
        response = c.get(path)
        assert response.is_success and key not in response.text and encrypted not in response.text
    assert not other.get("/api/models").json()["items"]
    for action in ("activate", "delete"):
        assert other.post(f"/api/models/{ref}/{action}").status_code == 404
    assert c.post("/api/models", json=body | {"key": "rejected-key"}).status_code == 422
    ai = c.get("/api/me").json()["ai"]
    assert ai["connection"] == ref
    prompt = {"question": "Привет", "ai": ai | {"consent": True}}
    assert c.post("/api/agent/" + box, json=prompt).json()["reply"] == "OK"
    assert calls[-1][1] == "Bearer " + key
    permission = f"/api/models/{ref}/consent"
    assert other.post(permission, json={"consent": False}).status_code == 404
    assert c.post(permission, json={"consent": False}).is_success
    assert c.post("/api/agent/" + box, json=prompt).status_code == 403
    assert c.post(permission, json={"consent": True}).is_success
    assert c.get("/api/me").json()["ai"]["chatConsent"]
    second = c.post("/api/models", json=body | {"model": "other"}).json()["id"]
    assert len(c.get("/api/models").json()["items"]) == 2
    assert c.post("/api/agent/" + box, json=prompt).status_code == 409
    assert c.post(f"/api/models/{ref}/activate").is_success
    assert c.post(f"/api/models/{ref}/delete").is_success
    assert c.get("/api/me").json()["ai"]["connection"] == "local"
    assert c.post(f"/api/models/{second}/activate").is_success
    assert c.post("/api/models/local/activate").is_success
    assert c.post("/api/security?delete=true", json={"password": "synthetic-testing"}).is_success
    with engine.connect() as db:
        assert not db.scalar(select(models.c.id))


def test_local_model(register, monkeypatch):
    from backend.models import CATALOG, LOCAL_MODELS

    monkeypatch.setenv("OPENMAIL_LOCAL_MODELS", "1")
    base = LOCAL_MODELS["Ollama"]
    monkeypatch.setitem(CATALOG, "Ollama", (base, []))
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    calls = []
    info = {"model_info": {"general.architecture": "qwen3"}}

    def fake(url, **kwargs):
        assert not kwargs.get("headers")
        assert not kwargs["trust_env"]
        if url.endswith("/api/show"):
            return httpx.Response(200, request=httpx.Request("POST", url), json=info)
        assert url == base + "/chat/completions"
        calls.append(kwargs["json"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "OK"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake)
    assert c.post("/api/models", json={"provider": "Ollama", "model": "qwen3:8b"}).is_success
    ai = c.get("/api/me").json()["ai"]
    assert ai["local"] and not ai["chatConsent"]
    mail = c.get("/api/mail/" + box).json()[0]["id"]
    prompt = {"question": "Привет", "current": mail, "ai": ai | {"consent": True}}
    assert c.post("/api/agent/" + box, json=prompt).is_success
    info["remote_host"] = "https://example.org"
    assert c.post("/api/agent/" + box, json=prompt).status_code == 503
    assert len(calls) == 2
