"""Run a timed Chromium workload against a disposable desktop profile."""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config

from .benchmark_mail import measure


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=int, default=120)
    args = parser.parse_args()
    if sys.platform not in ("darwin", "linux") or not 1 <= args.minutes <= 1440:
        parser.error("Use macOS or Linux and 1–1440 minutes")
    with tempfile.TemporaryDirectory() as home:
        root = "Library/Application Support" if sys.platform == "darwin" else ".local/share"
        state = Path(home) / root / "OpenMail"
        state.mkdir(parents=True)
        measure(state, 10000)
        command.stamp(Config("alembic.ini"), "head")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = str(sock.getsockname()[1])
        env = dict(os.environ, HOME=home, XDG_DATA_HOME=str(state.parent), OPENMAIL_PORT=port)
        proc = subprocess.Popen(
            [sys.executable, "-m", "scripts.desktop", "--managed"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        try:
            if not proc.stdout.readline().startswith(
                f"OpenMail: http://localhost:{port}/".encode()
            ):
                raise RuntimeError("Test engine did not start")
            subprocess.run(
                ["node", "web/soak.mjs", port, str(proc.pid), str(args.minutes)],
                check=True,
                timeout=args.minutes * 60 + 180,
            )
        finally:
            proc.stdin.close()
            proc.wait(timeout=30)


if __name__ == "__main__":
    main()
