"""Sign the reviewed release ZIP locally, never export the Keychain key."""

import hashlib
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

from build_mac import PUBLIC_KEY, sparkle
from package_release import NAME

dist = Path(__file__).resolve().parents[1] / "dist"
archive = Path(sys.argv[1]).resolve()
tag = NAME.replace("openmail-", "v")
account = "ru.neshtat.openmail.updates"
if (
    archive.name != "OpenMail-macOS-arm64.zip"
    or hashlib.sha256(archive.read_bytes()).hexdigest() != sys.argv[2]
):
    raise ValueError("Check release name and SHA-256")

with tempfile.TemporaryDirectory() as temp:
    folder = Path(temp)
    sparkle(dist, folder)
    subprocess.run(["ditto", "-x", "-k", archive, folder / "release"], check=True)
    app = folder / "release/OpenMail.app"
    subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    version, build = tag[1:].split("-alpha.")
    key = subprocess.check_output(
        [folder / "bin/generate_keys", "--account", account, "-p"], text=True
    )
    if not (
        key.strip() == PUBLIC_KEY == info["SUPublicEDKey"]
        and info["CFBundleIdentifier"] == "ru.neshtat.openmail"
        and info["CFBundleVersion"] == build
        and info["CFBundleShortVersionString"] == version
        and info["SURequireSignedFeed"]
        and info["SUVerifyUpdateBeforeExtraction"]
    ):
        raise ValueError("Unexpected signing key or application")
    sign = [folder / "bin/sign_update", "--account", account]
    signature = subprocess.check_output([*sign, "-p", archive], text=True).strip()
    subprocess.run([*sign, "--verify", archive, signature], check=True)
    feed = folder / "appcast.xml"
    url = f"https://github.com/NESHTAT/openmail/releases/download/{tag}/{archive.name}"
    feed.write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
<channel><title>OpenMail</title><item>
<title>OpenMail {tag}</title>
<sparkle:version>{build}</sparkle:version>
<sparkle:shortVersionString>{tag[1:]}</sparkle:shortVersionString>
<sparkle:minimumSystemVersion>13.0</sparkle:minimumSystemVersion>
<enclosure url="{url}" length="{archive.stat().st_size}"
 type="application/octet-stream" sparkle:edSignature="{signature}"/>
</item></channel></rss>
""")
    subprocess.run([*sign, feed], check=True)
    subprocess.run([*sign, "--verify", feed], check=True)
    (archive.parent / "appcast.xml").write_bytes(feed.read_bytes())
