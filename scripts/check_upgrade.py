"""Verify an in-place Sparkle upgrade on an isolated copy using the public feed."""

import argparse
import hashlib
import os
import plistlib
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from build_mac import PUBLIC_KEY
from smoke_desktop import running

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--local", action="store_true", help="Test upgrade and offline snapshot restore without Sparkle"
)
parser.add_argument("old", type=Path)
parser.add_argument("old_sha256")
parser.add_argument("new", type=Path)
parser.add_argument("new_sha256")
args = parser.parse_args()
info = "OpenMail.app/Contents/Info.plist"


def version(archive, digest):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError("Unexpected ZIP digest")
    with ZipFile(archive) as bundle:
        metadata = plistlib.loads(bundle.read(info))
    if not (
        metadata["CFBundleIdentifier"] == "ru.neshtat.openmail"
        and metadata["SUPublicEDKey"] == PUBLIC_KEY
        and metadata["SUFeedURL"] == "https://openmail.neshtat.ru/appcast.xml"
        and metadata["SURequireSignedFeed"]
        and metadata["SUVerifyUpdateBeforeExtraction"]
    ):
        raise ValueError("Unexpected update configuration")
    return int(metadata["CFBundleVersion"]), metadata["CFBundleShortVersionString"]


PROFILE = Path("Library/Application Support/OpenMail")


def manifest(directory):
    files = {}
    for path in directory.rglob("*"):
        if path.is_symlink():
            raise RuntimeError("Unexpected link in temporary profile")
        if path.is_file():
            with path.open("rb") as stream:
                files[path.relative_to(directory)] = hashlib.file_digest(stream, "sha256").digest()
    return files


def check_draft(app, home, password, phase):
    env = dict(
        os.environ,
        HOME=str(home),
        CFFIXED_USER_HOME=str(home),
        OPENMAIL_PORT="18188",
        IMAP_HOSTS="",
        OTP_SMTP_HOST="",
        AI_BASE="",
        AI_KEY="",
    )
    state = home / PROFILE
    database = state / "mail.sqlite"
    with running(app / "Contents/Helpers/OpenMailEngine", env) as engine:
        if not database.is_file():
            raise RuntimeError("Missing temporary desktop database")
        subprocess.run(
            ["node", root / "web/upgrade.mjs", phase],
            input=password,
            text=True,
            check=True,
            timeout=60,
        )
        if engine.poll() is not None:
            raise RuntimeError(f"Desktop engine exited early: {phase}")
    if engine.returncode != 0:
        raise RuntimeError(f"Desktop engine failed to stop cleanly: {phase}")
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("SELECT COUNT(*) FROM messages WHERE draft != ''").fetchone() != (2,):
            raise RuntimeError(f"Expected two persisted demo drafts: {phase}")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("Desktop profile integrity check failed")
    return (state / "openmail.key").read_bytes()


old, _ = version(args.old, args.old_sha256)
new, series = version(args.new, args.new_sha256)
if old >= new:
    parser.error("Expected an upgrade")

with tempfile.TemporaryDirectory() as temp:
    folder = Path(temp)
    home = folder / "profile"
    home.mkdir()
    subprocess.run(["ditto", "-x", "-k", args.old, folder], check=True)
    app = folder / "OpenMail.app"
    verify = ["codesign", "--verify", "--deep", "--strict", app]
    subprocess.run(verify, check=True)
    password = secrets.token_urlsafe(24)
    key = check_draft(app, home, password, "before")
    if args.local:
        # Both engines are stopped. Never open the upgraded database with the old engine.
        snapshot = folder / "snapshot"
        expected_files = manifest(home / PROFILE)
        shutil.copytree(home / PROFILE, snapshot)
        if manifest(snapshot) != expected_files:
            raise RuntimeError("Incomplete offline snapshot")
        candidate = folder / "candidate"
        candidate.mkdir()
        subprocess.run(["ditto", "-x", "-k", args.new, candidate], check=True)
        updated = candidate / "OpenMail.app"
        subprocess.run([*verify[:-1], updated], check=True)
        if check_draft(updated, home, password, "after") != key:
            raise RuntimeError("Desktop profile key changed during update")
        if check_draft(updated, home, password, "restart") != key:
            raise RuntimeError("Desktop profile key changed after restart")
        print(f"Local ZIPs {old} → {new}: profile key, SQLite integrity and drafts OK")
        restored = folder / "restored"
        shutil.copytree(snapshot, restored / PROFILE)
        if manifest(restored / PROFILE) != expected_files:
            raise RuntimeError("Restored profile differs from pre-upgrade snapshot")
        if check_draft(app, restored, password, "rollback") != key:
            raise RuntimeError("Desktop profile key changed during restore")
        if check_draft(app, restored, password, "restored") != key:
            raise RuntimeError("Restored profile key changed after restart")
        print(f"Rollback to build {old} from pre-upgrade snapshot: key, SQLite and drafts OK")
        raise SystemExit(0)
    driver = folder / "UpdateCheck.app"
    contents = driver / "Contents"
    binary = contents / "MacOS/UpdateCheck"
    binary.parent.mkdir(parents=True)
    frameworks = contents / "Frameworks"
    shutil.copytree(app / "Contents/Frameworks", frameworks, symlinks=True)
    (contents / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleIdentifier": "ru.neshtat.openmail.updatecheck",
                "CFBundleName": "UpdateCheck",
                "CFBundleExecutable": "UpdateCheck",
                "CFBundleVersion": "1",
                "CFBundlePackageType": "APPL",
                "LSUIElement": True,
            }
        )
    )
    subprocess.run(
        [
            "clang",
            "-fobjc-arc",
            "-F",
            frameworks,
            "-framework",
            "Sparkle",
            "-framework",
            "AppKit",
            "-Wl,-rpath,@executable_path/../Frameworks",
            root / "tests/UpdateCheck.m",
            "-o",
            binary,
        ],
        check=True,
    )
    subprocess.run(["codesign", "--force", "--sign", "-", driver], check=True)
    env = dict(
        os.environ,
        HOME=str(home),
        CFFIXED_USER_HOME=str(home),
        CHECK_TARGET=str(app.resolve()),
        CHECK_BUILD=str(new),
        CHECK_URL=f"https://github.com/NESHTAT/openmail/releases/download/v{series}-alpha.{new}/OpenMail-macOS-arm64.zip",
    )
    subprocess.run([binary, "--check"], env=env, check=True, timeout=180)
    deadline = time.monotonic() + 40
    with ZipFile(args.new) as expected:
        target_info = expected.read(info)
        while True:
            try:
                if (folder / info).read_bytes() == target_info:
                    break
            except FileNotFoundError:
                pass
            if time.monotonic() > deadline:
                raise TimeoutError("Sparkle did not replace the old build")
            time.sleep(0.25)
        subprocess.run(verify, check=True)
        for name in expected.namelist():
            path = folder / name
            if name.startswith("OpenMail.app/"):
                data = str(path.readlink()).encode() if path.is_symlink() else path.read_bytes()
                if data != expected.read(name):
                    raise ValueError(f"Mismatch in {name}")
    print(f"Sparkle: build {old} → {new} verified against the release ZIP")
    if check_draft(app, home, password, "after") != key:
        raise RuntimeError("Desktop profile key changed during update")
    print("Upgrade: profile key, SQLite integrity and draft editing OK")
