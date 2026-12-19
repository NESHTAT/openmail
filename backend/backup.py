"""Desktop snapshots. Only a fresh profile can consume a restore file."""

import errno
import os
import secrets
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAGIC = b"OpenMail-backup-v1\n"
BLOCK = 1024 * 1024
busy = threading.Lock()


def algorithm(key, salt):
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=MAGIC).derive(key)
    return algorithms.AES(derived)


def seal(source, archive, key):
    salt, nonce = secrets.token_bytes(32), secrets.token_bytes(12)
    encrypt = Cipher(algorithm(key, salt), modes.GCM(nonce)).encryptor()
    with source.open("rb") as src, archive.open("xb") as dst:
        dst.write(MAGIC + salt + nonce)
        while chunk := src.read(BLOCK):
            dst.write(encrypt.update(chunk))
        dst.write(encrypt.finalize())
        dst.write(encrypt.tag)
        dst.flush()
        os.fsync(dst.fileno())


def unseal(archive, key, output=None):
    with archive.open("rb") as src:
        if src.read(len(MAGIC)) != MAGIC:
            raise ValueError("Invalid archive")
        salt, nonce = src.read(32), src.read(12)
        start = src.tell()
        remaining = src.seek(-16, os.SEEK_END) - start
        if remaining <= 0:
            raise ValueError("Empty archive")
        decrypt = Cipher(algorithm(key, salt), modes.GCM(nonce, src.read(16))).decryptor()
        src.seek(start)
        while remaining:
            chunk = src.read(min(BLOCK, remaining))
            if not chunk:
                raise ValueError("Incomplete archive")
            remaining -= len(chunk)
            data = decrypt.update(chunk)
            if output is not None:
                output.write(data)
        decrypt.finalize()


def check(db):
    if (
        db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("Invalid database")


class ProfileChanged(Exception):
    pass


def require_space(state, size):
    if shutil.disk_usage(state).free < size + BLOCK:
        raise OSError(errno.ENOSPC, "Not enough space for a safe copy")


def clear_access(db):
    for table in ("sessions", "codes", "oauth_requests", "limits"):
        db.execute(f"DELETE FROM {table}")


def snapshot(state: Path, owner, password_hash, key):
    if (state / "openmail.key").read_bytes().strip() != key:
        raise ValueError("Profile key changed")
    # The temporary snapshot and sealed archive coexist until verification.
    require_space(state, 2 * (state / "mail.sqlite").stat().st_size)
    folder = state / "backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    name = f"OpenMail-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(4)}.openmail"
    with TemporaryDirectory(dir=state) as temp:
        copy = Path(temp) / "copy.sqlite"
        archive = Path(temp) / "sealed"
        url = (state / "mail.sqlite").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(url, uri=True)) as src, closing(sqlite3.connect(copy)) as dst:
            deadline = time.monotonic() + 600

            def progress(status, remaining, total):
                if time.monotonic() > deadline:
                    raise TimeoutError("Snapshot timed out")

            src.backup(dst, pages=256, progress=progress)
            if dst.execute("SELECT id,password FROM users").fetchall() != [(owner, password_hash)]:
                raise ProfileChanged
            with dst:
                clear_access(dst)
            dst.execute("VACUUM")
            check(dst)
        seal(copy, archive, key)
        unseal(archive, key)
        archive.rename(folder / name)
    return name


def restore(state: Path):
    archive = state / "restore.openmail"
    if not archive.exists():
        return
    target = state / "mail.sqlite"
    if any(state.glob("mail.sqlite*")):
        raise FileExistsError("Restore requires an empty profile")
    key = (state / "openmail.key").read_bytes().strip()
    require_space(state, archive.stat().st_size)
    with TemporaryDirectory(dir=state) as temp:
        copy = Path(temp) / "restored.sqlite"
        with copy.open("xb") as output:
            unseal(archive, key, output)
            output.flush()
            os.fsync(output.fileno())
        with closing(sqlite3.connect(copy)) as db:
            db.execute("PRAGMA journal_mode=DELETE")
            check(db)
            with db:
                clear_access(db)
                # The original may already have sent these since the snapshot.
                db.execute(
                    """UPDATE letters SET delivery='unknown', revision=revision+1,
                       scheduled_at=NULL,scheduled_route=NULL
                       WHERE delivery IN ('scheduled','sending')"""
                )
                db.execute("UPDATE accounts SET lease=NULL, due=0 WHERE lease IS NOT NULL")
            check(db)
        # Atomic creation without clobbering another concurrent launch.
        os.link(copy, target)
    archive.rename(state / f"restored-{secrets.token_hex(8)}.openmail")
