"""Verify that the shipped ZIP starts with a clean, offline profile."""

import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

import httpx


def main():
    (archive,) = Path("dist").glob("OpenMail-*.zip")
    with tempfile.TemporaryDirectory() as folder:
        profile = Path(folder) / "profile"
        profile.mkdir()
        name = "OpenMail.exe" if os.name == "nt" else "OpenMail"
        with ZipFile(archive) as bundle:
            if sorted(bundle.namelist()) != ["LICENSE", name]:
                raise ValueError("Unexpected desktop archive contents")
            executable = Path(bundle.extract(name, Path(folder) / "app"))
        executable.chmod(0o700)
        env = os.environ.copy()
        for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "XDG_DATA_HOME"):
            env[key] = str(profile)
        env.update(OPENMAIL_NO_BROWSER="1", OPENMAIL_PORT="18188", IMAP_HOSTS="")
        proc = subprocess.Popen(
            [str(executable)], cwd=executable.parent, env=env, start_new_session=os.name != "nt"
        )
        try:
            with httpx.Client(base_url="http://127.0.0.1:18188", trust_env=False) as client:
                deadline = time.monotonic() + 60
                while True:
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("Desktop startup failed")
                    try:
                        health = client.get("/api/health")
                        break
                    except httpx.ConnectError:
                        time.sleep(0.5)
                assert health.raise_for_status().json() == {"ok": True}
                assert client.get("/api/me").status_code == 401
                assert "OpenMail" in client.get("/", follow_redirects=True).raise_for_status().text
                print(f"{archive.name}: startup, UI and session checks passed")
        finally:
            if proc.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], check=True)
                else:
                    os.killpg(proc.pid, signal.SIGINT)
                proc.wait(timeout=20)
            if os.name == "nt":
                # Windows can keep the image mapped briefly after taskkill exits.
                deadline = time.monotonic() + 15
                while True:
                    try:
                        executable.unlink()
                        break
                    except PermissionError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.25)


if __name__ == "__main__":
    main()
