import os
import tempfile

import pytest
from cryptography.fernet import Fernet

temp = tempfile.TemporaryDirectory()
os.environ.update(
    OPENMAIL_HOSTS="testserver",
    DATABASE_URL="sqlite:///" + temp.name + "/test.db",
    OPENMAIL_KEY=Fernet.generate_key().decode(),
    OPENMAIL_HTTPS="0",
    OTP_SMTP_HOST="",
    IMAP_HOSTS="imap.example.org",
    AI_BASE="",
    AI_KEY="",
    AI_MODEL="",
)


@pytest.fixture(autouse=True)
def isolate():
    from backend.db import engine, schema

    schema.create_all(engine)
    yield
    schema.drop_all(engine)


@pytest.fixture()
def register(monkeypatch):
    from fastapi.testclient import TestClient

    from backend import auth
    from backend.main import app

    inbox = {}
    monkeypatch.setenv("OTP_SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(auth, "deliver", lambda email, code: inbox.update({email: code}))

    def create(email="one@example.org"):
        client = TestClient(app, headers={"X-OpenMail": "1"})
        data = dict(email=email, action="register")
        assert client.post("/api/code", json=data).status_code == 200
        data.update(password="synthetic-testing", code=inbox[email])
        assert client.post("/api/auth", json=data).status_code == 200
        return client

    return create, inbox
