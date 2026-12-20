import json

import httpx


def test_conversation_sources_and_scope(register):
    create, _ = register
    c, other = create(), create("another@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    foreign = other.post("/api/accounts", json={"demo": True}).json()
    target = other.get("/api/mail/" + foreign).json()[0]["id"]
    path = "/api/agent/" + box
    hits = c.post(path, json={"question": "Открытые поручения"}).json()["sources"]
    previous = [hit["id"] for hit in hits]
    answer = c.post(path, json={"question": "Кто написал второе?", "previous": previous}).json()
    assert "Илья Левин" in answer["reply"]
    assert answer["sources"][0]["id"] == previous[1]
    assert not c.post(path, json={"question": "Подробнее", "previous": [target]}).json()["sources"]
    answer = c.post(
        path, json={"question": "Что от меня хотят в этом письме?", "current": previous[0]}
    ).json()
    assert "Пришлите комментарии" in answer["reply"]


def test_chat_model_only_with_consent(register, monkeypatch):
    c = register[0]()
    box = c.post("/api/accounts", json={"demo": True}).json()
    path = "/api/agent/" + box
    from scripts.groq import BASE, MODEL

    monkeypatch.setenv("AI_BASE", BASE)
    monkeypatch.setenv("AI_MODEL", MODEL)
    calls = []

    def fake(url, **kwargs):
        assert url == BASE + "/chat/completions"
        assert kwargs["json"]["max_completion_tokens"] == 1200
        assert kwargs["json"]["reasoning_effort"] == "low"
        calls.append(kwargs["json"]["messages"])
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={"choices": [{"message": {"content": "Привет!"}}]},
        )

    monkeypatch.setattr(httpx, "post", fake)
    body = {"question": "Привет"}
    assert c.post(path, json=body).is_success
    body["ai"] = {"base": BASE, "model": MODEL}
    assert c.post(path, json=body).status_code == 422
    body["ai"]["consent"] = True
    assert c.post(path, json=body | {"current": "unknown"}).status_code == 404
    assert not calls
    assert c.post(path, json=body).json()["reply"] == "Привет!"
    assert len(calls) == 1 and "email" not in calls[0][-1]["content"]

    first, second = c.get("/api/mail/" + box).json()[:2]
    attached = body | {"current": first["id"]}
    assert c.post(path, json=attached).status_code == 403
    body["ai"]["approvedMail"] = second["id"]
    assert c.post(path, json=attached).status_code == 403
    assert len(calls) == 1
    body["ai"]["approvedMail"] = first["id"]
    assert c.post(path, json=attached).is_success
    assert json.loads(calls[-1][-1]["content"])["email"] == {
        "subject": first["subject"],
        "body": first["body"][:12000],
    }
    del body["ai"]["approvedMail"]
    assert c.post(path, json=attached).status_code == 403
    assert len(calls) == 2
