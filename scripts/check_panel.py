"""Exercise the native window and popover with a temporary profile on a logged-in Mac."""

import os
import plistlib
import shutil
import sqlite3
import subprocess
import tempfile
from contextlib import closing
from pathlib import Path

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as temp:
    profile = Path(temp)
    bundle = profile / "PanelCheck.app"
    shutil.copytree(root / "dist/OpenMail.app", bundle, symlinks=True)
    info = bundle / "Contents/Info.plist"
    data = plistlib.loads(info.read_bytes())
    data["CFBundleIdentifier"] = "ru.neshtat.openmail.panelcheck"
    data["SUEnableAutomaticChecks"] = False
    info.write_bytes(plistlib.dumps(data))
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "6",
            "-target",
            "arm64-apple-macos13.0",
            "-D",
            "TEST_PANEL",
            "-F",
            bundle / "Contents/Frameworks",
            "-Xlinker",
            "-rpath",
            "-Xlinker",
            "@executable_path/../Frameworks",
            *sorted((root / "desktop/mac").glob("*.swift")),
            root / "tests/PanelCheck.swift",
            "-o",
            bundle / "Contents/MacOS/OpenMail",
        ],
        check=True,
    )
    subprocess.run(["codesign", "--force", "--sign", "-", bundle], check=True)
    env = dict(os.environ, HOME=temp, IMAP_HOSTS="", OTP_SMTP_HOST="", CFFIXED_USER_HOME=temp)
    # Allow for engine startup, navigation and the bounded UI waits in PanelCheck.swift.
    subprocess.run([bundle / "Contents/MacOS/OpenMail"], env=env, check=True, timeout=180)
    database = profile / "Library/Application Support/OpenMail/mail.sqlite"
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        drafts = db.execute("SELECT json_extract(content, '$.html') FROM letters").fetchall()
        if drafts != [("Проверка выхода",)]:
            raise RuntimeError("Unexpected composer contents after immediate quit")
    print("WebKit: composer saved on immediate quit")
