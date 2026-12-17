import base64
import os
import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.umask(0o077)
with (root / ".env").open("x") as f:
    f.write(
        (root / ".env.example")
        .read_text()
        .replace(
            "OPENMAIL_KEY=",
            "OPENMAIL_KEY=" + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        )
        .replace("POSTGRES_PASSWORD=", "POSTGRES_PASSWORD=" + secrets.token_hex(24))
    )
