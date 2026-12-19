"""Self-contained desktop launcher. Keep user data outside the extracted runtime."""

import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

import certifi
import uvicorn
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet

from backend.backup import restore
from backend.connector import PROVIDERS


def data_dir():
    if sys.platform == "darwin":
        root = Path.home() / "Library/Application Support"
    elif os.name == "nt":
        root = Path(os.environ["LOCALAPPDATA"])
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    return root / "OpenMail"


def main():
    os.umask(0o077)
    managed = "--managed" in sys.argv
    os.chdir(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    state = data_dir()
    state.mkdir(parents=True, exist_ok=True)
    key = state / "openmail.key"
    db = state / "mail.sqlite"
    restore(state)
    if not key.exists():
        if db.exists():
            sys.exit(f"Восстановите {key} из резервной копии.")
        with key.open("xb") as file:
            file.write(Fernet.generate_key())
    os.environ.update(
        DATABASE_URL=f"sqlite:///{db.as_posix()}",
        OPENMAIL_KEY=key.read_text().strip(),
        OPENMAIL_HOSTS="127.0.0.1,localhost",
        OPENMAIL_HTTPS="0",
        OPENMAIL_LOCAL_MODELS="1",
        SSL_CERT_FILE=certifi.where(),
    )
    # An operator-supplied list, including an empty one, always takes precedence.
    os.environ["OPENMAIL_DESKTOP_CUSTOM_IMAP"] = "0" if "IMAP_HOSTS" in os.environ else "1"
    os.environ.setdefault("IMAP_HOSTS", ",".join(PROVIDERS))
    command.upgrade(Config("alembic.ini"), "head")
    from backend.main import app
    from backend.worker import run

    app.state.desktop = True
    app.state.profile = state
    port = int(os.getenv("OPENMAIL_PORT", "18082"))
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            loop="asyncio",
            http="h11",
            ws="none",
            access_log=False,
            proxy_headers=False,
        )
    )

    def watch_parent():
        # The app keeps the pipe open until Quit. EOF also covers an unexpected exit.
        sys.stdin.buffer.read(1)
        server.should_exit = True

    def ready():
        while not server.started:
            time.sleep(0.05)
        url = f"http://localhost:{port}/"
        print(f"OpenMail: {url} | Ctrl+C to stop", flush=True)
        if managed:
            threading.Thread(target=watch_parent, daemon=True).start()
        elif not os.getenv("OPENMAIL_NO_BROWSER"):
            webbrowser.open(url)
        run(heartbeat=False)

    threading.Thread(target=ready, daemon=True).start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
