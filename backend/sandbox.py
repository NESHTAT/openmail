"""One local Unix socket; one resource-limited interpreter per file."""

import os
import socket
import subprocess
import sys
from pathlib import Path

from .documents import FORMATS

SOCKET = "/run/openmail/document.sock"
LIMIT = 1_000_000


def receive(conn, limit):
    data = bytearray()
    while True:
        chunk = conn.recv(65536)
        if not chunk:
            return bytes(data)
        data.extend(chunk)
        if len(data) > limit:
            raise ValueError()


def request(kind, data):
    if kind not in FORMATS or not 0 < len(data) <= LIMIT:
        raise ValueError()
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(28)
        conn.connect(SOCKET)
        conn.sendall(kind.encode("ascii") + b"\n" + data)
        conn.shutdown(socket.SHUT_WR)
        result = receive(conn, 160000).decode()
        if not result.strip() or "\0" in result or len(result) > 40000:
            raise ValueError()
        return result


def decode():
    import resource

    for key, value in [
        (resource.RLIMIT_AS, 256 * 1024**2),
        (resource.RLIMIT_CPU, 3),
        (resource.RLIMIT_FSIZE, 0),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_NOFILE, 32),
    ]:
        resource.setrlimit(key, (value, value))
    from backend.documents import extract

    kind = sys.stdin.buffer.readline(6).strip().decode("ascii")
    data = sys.stdin.buffer.read(LIMIT + 1)
    sys.stdout.buffer.write(extract(kind, data).encode())


def serve():
    os.umask(0o077)
    Path(SOCKET).unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(SOCKET)
        server.listen(4)
        while True:
            conn, _ = server.accept()
            with conn:
                conn.settimeout(4)
                try:
                    raw = receive(conn, LIMIT + 5)
                    if not raw:
                        continue
                    result = subprocess.run(
                        [sys.executable, "-B", "-m", "backend.sandbox", "decode"],
                        input=raw,
                        capture_output=False,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        timeout=25,
                        env={},
                        check=True,
                    )
                    conn.sendall(result.stdout)
                except (ValueError, OSError, subprocess.SubprocessError):
                    continue


if __name__ == "__main__":
    if sys.argv[1:] == ["decode"]:
        decode()
    else:
        serve()
