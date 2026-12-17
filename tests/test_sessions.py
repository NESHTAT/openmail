from backend.status import report


def test_sessions_and_admin(register):
    create, _ = register
    c = create()
    old = c.cookies["om"]
    assert c.post(
        "/api/auth",
        json={"action": "login", "email": "one@example.org", "password": "synthetic-testing"},
    ).is_success
    rows = c.get("/api/sessions").json()
    assert len(rows) == 2
    other = next(row["ref"] for row in rows if not row["current"])
    assert c.post("/api/sessions/" + other).is_success
    assert c.get("/api/me", headers={"cookie": "om=" + old}).status_code == 401
    assert c.post("/api/accounts", json={"demo": True}).is_success
    assert report() == {"users": 1, "connectors": {"Демо": 1}, "due": 0, "ai_configured": False}


def test_otp_lockout(register):
    create, inbox = register
    c = create()
    payload = {"action": "reset", "email": "one@example.org"}
    c.post("/api/code", json=payload)
    payload.update(password="new-password-123", code="invalid")
    for _ in range(5):
        assert c.post("/api/auth", json=payload).status_code == 401
    payload["code"] = inbox[payload["email"]]
    assert c.post("/api/auth", json=payload).status_code == 401
