"""Verify that the shipped ZIP starts with a clean, offline profile."""

import os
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
        for key in (
            "HOME",
            "USERPROFILE",
            "LOCALAPPDATA",
            "APPDATA",
            "XDG_CONFIG_HOME",
            "XDG_DATA_HOME",
        ):
            env[key] = str(profile)
        env.update(OPENMAIL_NO_BROWSER="1", OPENMAIL_PORT="18188", IMAP_HOSTS="")
        proc = subprocess.Popen(
            [str(executable), "--managed"],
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
                proc.stdin.close()
                proc.wait(timeout=20)
        if sys.platform != "darwin":
            if sys.platform == "linux" and "--installed" in sys.argv:
                launcher = "/opt/OpenMail/OpenMail"
            subprocess.run(
                [app / launcher, "--check-window", f"--user-data-dir={profile / 'chromium'}"],
                env=env,
                check=True,
                timeout=100,
            )
            print(f"{archive.name}: login window, renderer isolation and shutdown passed")


if __name__ == "__main__":
    main()
