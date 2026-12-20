import os
import ssl
import tempfile
from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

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


@pytest.fixture
def mail_tls(monkeypatch, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "imap.example.org")])
    start = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .issuer_name(name)
        .subject_name(name)
        .public_key(key.public_key())
        .serial_number(42)
        .not_valid_before(start - timedelta(days=1))
        .not_valid_after(start + timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("imap.example.org"), x509.DNSName("smtp.example.org")]
            ),
            False,
        )
        .sign(key, hashes.SHA256())
    )
    path = tmp_path / "fixture.pem"
    path.write_bytes(
        cert.public_bytes(serialization.Encoding.PEM)
        + key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(path)
    monkeypatch.setenv("SSL_CERT_FILE", str(path))
    return ctx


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
