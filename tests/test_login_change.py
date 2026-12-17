def test_login_change_requires_verification_and_preserves_mail(register, monkeypatch):
    create, inbox = register
    c = create()
    box = c.post("/api/accounts", json={"demo": True}).json()
    body = {"email": "new@example.org", "password": "synthetic-testing"}
    assert c.post("/api/login-email", json=body | {"password": "wrong"}).status_code == 403
    assert c.post("/api/login-email", json=body).json()["verify"]
    code = inbox[body["email"]]
    assert (
        c.post(
            "/api/login-email", json=body | {"email": "other@example.org", "code": code}
        ).status_code
        == 403
    )
    assert c.post("/api/login-email", json=body | {"code": code}).is_success
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/auth", json=body | {"action": "login"}).is_success
    assert c.get("/api/me").json()["accounts"][0]["id"] == box
    monkeypatch.setenv("OTP_SMTP_HOST", "")
    create_second = body | {"action": "register", "email": "two@example.org"}
    assert c.post("/api/auth", json=create_second).is_success
    assert c.post("/api/login-email", json=body).status_code == 409
    assert c.post("/api/login-email", json=body | {"email": "third@example.org"}).json() == {
        "verify": False
    }
