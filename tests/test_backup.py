import errno
import shutil
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet

from backend import auth, backup
from backend.db import engine, letters
from backend.main import app


def test_desktop_recovery(register, tmp_path, monkeypatch):
    client = register[0]()
    box = client.post("/api/accounts", json={"demo": True}).json()
    password = {"password": "synthetic-testing"}
    assert client.post("/api/backup", json=password).status_code == 404
    monkeypatch.setattr(app.state, "desktop", True, raising=False)
    monkeypatch.setattr(app.state, "profile", tmp_path, raising=False)
    assert client.post("/api/backup", json={"password": "bad"}).status_code == 403
    with engine.begin() as db:
        for i, status in enumerate([None, "scheduled", "sending", "sent"]):
            db.execute(
                letters.insert().values(
                    id=str(i),
                    account=box,
                    delivery=status,
                    scheduled_at=1 if status == "scheduled" else None,
                    scheduled_route="route" if status == "scheduled" else None,
                    content={"subject": "private-draft"},
                    files=[],
                    revision=4,
                    updated=1,
                )
            )

    def copy_db():
        with engine.connect() as db, closing(sqlite3.connect(tmp_path / "mail.sqlite")) as dst:
            db.connection.driver_connection.backup(dst)

    copy_db()
    (tmp_path / "openmail.key").write_bytes(auth.key)
    result = client.post("/api/backup", json=password)
    assert result.is_success
    archive = tmp_path / "backups" / result.json()["name"]
    assert b"private-draft" not in archive.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
        assert client.post("/api/backup", json=password).status_code == 507
    with monkeypatch.context() as patch:

        def full(_):
            raise OSError(errno.ENOSPC, "disk full")

        patch.setattr(backup.os, "fsync", full)
        assert client.post("/api/backup", json=password).status_code == 507
        assert list((tmp_path / "backups").iterdir()) == [archive]
    register[0]("other@example.org")
    copy_db()
    assert client.post("/api/backup", json=password).status_code == 409
    assert list((tmp_path / "backups").iterdir()) == [archive]
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    source = fresh / "restore.openmail"
    key = fresh / "openmail.key"
    target = fresh / "mail.sqlite"
    shutil.copyfile(archive, source)
    key.write_bytes(Fernet.generate_key())
    with pytest.raises(InvalidTag):
        backup.restore(fresh)
    assert not target.exists()
    key.write_bytes(auth.key)
    source.write_bytes(archive.read_bytes()[:-1])
    with pytest.raises(InvalidTag):
        backup.restore(fresh)
    assert not target.exists()
    shutil.copyfile(archive, source)
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
        with pytest.raises(OSError) as exc:
            backup.restore(fresh)
        assert exc.value.errno == errno.ENOSPC and not target.exists() and source.exists()
    backup.restore(fresh)
    with closing(sqlite3.connect(target)) as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone() == (0,)
        assert db.execute("SELECT delivery,revision FROM letters ORDER BY id").fetchall() == [
            (None, 4),
            ("unknown", 5),
            ("unknown", 5),
            ("sent", 4),
        ]
        assert not db.execute(
            "SELECT id FROM letters WHERE scheduled_at IS NOT NULL OR scheduled_route IS NOT NULL"
        ).fetchone()
        assert (
            "private-draft" in db.execute("SELECT content FROM letters WHERE id='0'").fetchone()[0]
        )
    shutil.copyfile(archive, source)
    with pytest.raises(FileExistsError):
        backup.restore(fresh)
