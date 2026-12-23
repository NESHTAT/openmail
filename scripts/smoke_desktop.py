"""Verify that the shipped ZIP starts with a clean, offline profile."""

import os
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path
from zipfile import ZipFile

import httpx


@contextmanager
def running(executable, env):
    proc = subprocess.Popen(
        [str(executable), "--managed"],
        cwd=executable.parent,
        env=env,
        start_new_session=os.name != "nt",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        timeout = threading.Timer(60, proc.kill)
        timeout.start()
        try:
            ready = proc.stdout.readline()
        finally:
            timeout.cancel()
        if not ready.startswith(b"OpenMail: http://localhost:18188/"):
            raise RuntimeError("Desktop startup failed")
        yield proc
    finally:
        if proc.poll() is None:
            proc.stdin.close()
            proc.wait(timeout=20)


def crash(proc):
    # The single-file bundle has both a bootloader and an engine process.
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], check=True)
    else:
        os.killpg(proc.pid, signal.SIGKILL)
    assert proc.wait(timeout=20) != 0


def recovery(executable, env, profile):
    credentials = dict(email="fixture@example.org", password=secrets.token_urlsafe(24))
    with httpx.Client(
        base_url="http://127.0.0.1:18188", trust_env=False, headers={"X-OpenMail": "1"}, timeout=30
    ) as client:
        with running(executable, env) as proc:
            assert client.get("/api/health").raise_for_status().json() == {"ok": True}
            assert client.get("/api/me").status_code == 401
            assert "OpenMail" in client.get("/", follow_redirects=True).raise_for_status().text
            client.post("/api/auth", json=dict(action="register", **credentials)).raise_for_status()
            box = client.post("/api/accounts", json={"demo": True}).raise_for_status().json()
            path = "/api/mail/" + box
            message = client.get(path).raise_for_status().json()[0]
            document = "/api/documents/" + message["id"]
            assert client.get(document).raise_for_status().json() == []
            client.post(document + "/0").raise_for_status()
            client.post(
                "/api/message/" + message["id"],
                json={"draft": "Проверка восстановления", "previous_draft": ""},
            ).raise_for_status()
            letters = "/api/letters/" + box
            draft = dict(revision=0, content=dict(to="fixture@example.org", html="Тест"))
            ids = [
                client.post(letters + "/new", json=draft).raise_for_status().json()["id"]
                for _ in range(2)
            ]
            (key,) = profile.rglob("openmail.key")
            state = key.parent
            database = state / "mail.sqlite"
            due = int(time.time()) + 3600
            # Simulate the committed claims without opening an SMTP connection.
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("UPDATE letters SET delivery='sending' WHERE id=?", (ids[0],))
                db.execute(
                    "UPDATE letters SET delivery='scheduled', scheduled_at=? WHERE id=?",
                    (due, ids[1]),
                )
                db.execute("UPDATE accounts SET lease='fixture', due=? WHERE id=?", (due, box))
            second = subprocess.run(
                [str(executable), "--managed"],
                env=env | {"OPENMAIL_PORT": "18189"},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=60,
            )
            assert second.returncode != 0 and b"OpenMail:" in second.stderr
            assert client.get(letters + "/" + ids[0]).json()["delivery"] == "sending"
            crash(proc)
        with running(executable, env):
            with closing(sqlite3.connect(database)) as db:
                assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                assert db.execute(
                    "SELECT lease,due FROM accounts WHERE id=?", (box,)
                ).fetchone() == (None, 0)
            assert (
                client.get(path).raise_for_status().json()[0]["draft"] == "Проверка восстановления"
            )
            interrupted = letters + "/" + ids[0]
            search = "/api/agent/" + box
            query = {"question": "Во вложениях: каталог"}
            hits = client.post(search, json=query).raise_for_status().json()["sources"]
            assert len(hits) == 1 and hits[0]["id"] == message["id"] and hits[0]["part"] == 0
            row = client.get(interrupted).raise_for_status().json()
            assert row["delivery"] == "unknown" and row["revision"] == 2
            assert (
                client.post(
                    interrupted + "/send", json=dict(revision=2, confirmed=True, smtp="demo")
                ).status_code
                == 409
            )
            queued = client.get(letters + "/" + ids[1]).raise_for_status().json()
            assert queued["delivery"] == "scheduled" and queued["scheduled_at"] == due
            print("Desktop crash: exclusive profile, draft, sync lease and outbox OK")
            name = (
                client.post("/api/backup", json={"password": credentials["password"]})
                .raise_for_status()
                .json()["name"]
            )
        old = state.with_name("Original")
        state.rename(old)
        state.mkdir()
        shutil.copyfile(old / "openmail.key", key)
        shutil.copyfile(old / "backups" / name, state / "restore.openmail")
        with running(executable, env):
            assert client.get("/api/me").status_code == 401
            client.post("/api/auth", json=dict(action="login", **credentials)).raise_for_status()
            assert [r["delivery"] for r in client.get(letters).json()] == ["unknown", "unknown"]
            restored = client.get(path).raise_for_status().json()[0]
            assert client.post(search, json=query).raise_for_status().json()["sources"] == hits
            client.post(document + "/0/remove").raise_for_status()
            assert not client.post(search, json=query).raise_for_status().json()["sources"]
            print("Desktop CSV: indexing, search after restart, restore and removal OK")
            if restored["id"] != message["id"] or restored["draft"] != "Проверка восстановления":
                raise RuntimeError("Unexpected restored demo message")
    return credentials["password"], database, restored["id"]


def verify_window_draft(database, message_id):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("Desktop profile integrity check failed after window exit")
        row = db.execute("SELECT draft FROM messages WHERE id=?", (message_id,)).fetchone()
        if row != ("Проверка выхода Electron",):
            raise RuntimeError("Last editor change was not persisted on window exit")


def main():
    (archive,) = Path("dist").glob("OpenMail-*.zip")
    with tempfile.TemporaryDirectory() as folder:
        profile = Path(folder) / "profile"
        profile.mkdir()
        name = "OpenMail.exe" if os.name == "nt" else "OpenMail"
        with ZipFile(archive) as bundle:
            if sys.platform == "darwin":
                contents = "OpenMail.app/Contents/"
                name = contents + "Helpers/OpenMailEngine"
                expected = {
                    "LICENSE",
                    name,
                    contents + "MacOS/OpenMail",
                    contents + "Resources/OpenMail.icns",
                    contents + "Resources/launch.html",
                    contents + "Resources/Sparkle-LICENSE",
                    contents + "Resources/pixel-rest.png",
                    contents + "Resources/pixel-wave.png",
                    contents + "Resources/pixel-blink.png",
                    contents + "Info.plist",
                    contents + "_CodeSignature/CodeResources",
                }
                framework = contents + "Frameworks/Sparkle.framework/"
                expected.update(n for n in bundle.namelist() if n.startswith(framework))
                expected.add(framework + "Versions/B/Sparkle")
            else:
                launcher = "OpenMail/" + name
                name = "OpenMail/resources/OpenMailEngine" + (".exe" if os.name == "nt" else "")
                expected = set(bundle.namelist())
                if not {
                    launcher,
                    name,
                    "OpenMail/resources/app/main.cjs",
                    "OpenMail/resources/app/launch.html",
                    "OpenMail/LICENSE",
                    "OpenMail/LICENSES.chromium.html",
                }.issubset(expected):
                    raise ValueError("Incomplete window bundle")
                if "OpenMail/resources/default_app.asar" in expected:
                    raise ValueError("Unexpected default app")
            if set(bundle.namelist()) != expected:
                raise ValueError("Unexpected desktop archive contents")
            app = Path(folder) / "app"
            if sys.platform == "darwin":
                subprocess.run(["ditto", "-x", "-k", archive, app], check=True)
            else:
                bundle.extractall(app)
                for item in bundle.infolist():
                    if item.external_attr >> 16 & 0o111:
                        (app / item.filename).chmod(0o755)
            executable = app / name
        executable.chmod(0o700)
        if sys.platform == "darwin":
            (app / contents / "MacOS/OpenMail").chmod(0o700)
            subprocess.run(
                ["codesign", "--verify", "--deep", "--strict", app / "OpenMail.app"], check=True
            )
        env = os.environ.copy()
        # A forced exit can leave the bootloader's extracted runtime behind.
        env.update(TMPDIR=folder, TEMP=folder, TMP=folder)
        for key in (
            "HOME",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
        ):
            env[key] = str(profile)
        env.update(OPENMAIL_NO_BROWSER="1", OPENMAIL_PORT="18188", IMAP_HOSTS="", OTP_SMTP_HOST="")
        password, database, message_id = recovery(executable, env, profile)
        print(f"{archive.name}: startup, UI, session and backup recovery passed")
        if sys.platform != "darwin":
            if sys.platform == "linux" and "--installed" in sys.argv:
                launcher = "/opt/OpenMail/OpenMail"
            subprocess.run(
                [app / launcher, "--check-window", f"--user-data-dir={profile / 'chromium'}"],
                env=env | {"OPENMAIL_CHECK_PASSWORD": password},
                check=True,
                timeout=100,
            )
            verify_window_draft(database, message_id)
            package = "Installed DEB" if Path(launcher).is_absolute() else archive.name
            print(f"{package}: renderer isolation and draft on immediate window close passed")


if __name__ == "__main__":
    main()
