"""Verify that the shipped ZIP starts with a clean, offline profile."""

import os
import signal
import subprocess
import sys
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
            if sys.platform == "darwin":
                contents = "OpenMail.app/Contents/"
                name = contents + "Helpers/OpenMailEngine"
                expected = {
                    "LICENSE",
                    name,
                    contents + "MacOS/OpenMail",
                    contents + "Resources/OpenMail.icns",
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
                expected = {"LICENSE", name}
            if set(bundle.namelist()) != expected:
                raise ValueError("Unexpected desktop archive contents")
            app = Path(folder) / "app"
            if sys.platform == "darwin":
                subprocess.run(["ditto", "-x", "-k", archive, app], check=True)
            else:
                bundle.extractall(app)
            executable = app / name
        executable.chmod(0o700)
        if sys.platform == "darwin":
            (app / contents / "MacOS/OpenMail").chmod(0o700)
            subprocess.run(
                ["codesign", "--verify", "--deep", "--strict", app / "OpenMail.app"], check=True
            )
        env = os.environ.copy()
        for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "XDG_DATA_HOME"):
            env[key] = str(profile)
        env.update(OPENMAIL_NO_BROWSER="1", OPENMAIL_PORT="18188", IMAP_HOSTS="")
        proc = subprocess.Popen(
            [str(executable), *(["--managed"] if sys.platform == "darwin" else [])],
            cwd=executable.parent,
            env=env,
            start_new_session=os.name != "nt",
            stdin=subprocess.PIPE,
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
                if sys.platform == "darwin":
                    proc.stdin.close()
                elif os.name == "nt":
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
