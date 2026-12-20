"""Verify an in-place Sparkle upgrade on an isolated copy using the public feed."""

import argparse
import hashlib
import os
import plistlib
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import ZipFile

from build_mac import PUBLIC_KEY

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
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
