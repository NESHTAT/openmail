"""Loopback development server with its own SQLite database and key."""

import os
import subprocess
import sys
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet

from backend.connector import PROVIDERS


def main():
    os.chdir(Path(__file__).resolve().parents[1])
    os.umask(0o077)
    state = Path("secrets/local")
    state.mkdir(parents=True, exist_ok=True)
    key = state / "openmail.key"
    db = state / "mail.sqlite"
    if not key.exists():
        if db.exists():
            sys.exit("Восстановите secrets/local/openmail.key из резервной копии.")
        with key.open("xb") as file:
            file.write(Fernet.generate_key())
    os.environ.update(
        DATABASE_URL=f"sqlite:///{db}",
        OPENMAIL_KEY=key.read_text().strip(),
        OPENMAIL_HOSTS="127.0.0.1,localhost",
        OPENMAIL_HTTPS="0",
    )
    os.environ.setdefault("IMAP_HOSTS", ",".join(PROVIDERS))
    os.environ.setdefault("OPENMAIL_LOCAL_MODELS", "1")
    command.upgrade(Config("alembic.ini"), "head")
    worker = subprocess.Popen([sys.executable, "-m", "backend.worker"])
    try:
        uvicorn.run(
            "backend.main:app", host="127.0.0.1", port=18080, access_log=False, proxy_headers=False
        )
    finally:
        worker.terminate()
        worker.wait()


if __name__ == "__main__":
    main()
