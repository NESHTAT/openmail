"""Package the verified Chromium runtime alongside the managed Python engine."""

import hashlib
import subprocess
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

VERSION = "45.8.1"
DIGESTS = {
    "linux": "d481723fa62485b11f9fb475f8d22b4d5646f39a500d4b4767f105c98140ed97",
    "win32": "79952d052efe63056a11e868b1261585222a2bad42591d92ee90e7c0e10d1178",
}


def build_window(root, archive, engine, system, launch):
    suffix = ".exe" if system == "win32" else ""
    runtime = archive.parent / f"electron-v{VERSION}-{system}-x64.zip"
    if not runtime.exists():
        url = f"https://github.com/electron/electron/releases/download/v{VERSION}/{runtime.name}"
        subprocess.run(["curl", "-fsSL", "--retry", "3", url, "-o", runtime], check=True)
    if hashlib.sha256(runtime.read_bytes()).hexdigest() != DIGESTS[system]:
        raise ValueError("Invalid Electron distribution")
    with ZipFile(runtime) as source, ZipFile(archive, "w", ZIP_DEFLATED) as out:

        def write(name, data, executable=False):
            info = ZipInfo("OpenMail/" + name)
            info.create_system = 3
            info.external_attr = (0o100755 if executable else 0o100644) << 16
            out.writestr(info, data, compress_type=ZIP_DEFLATED)

        for item in source.infolist():
            name = item.filename
            if item.is_dir() or name == "resources/default_app.asar":
                continue
            if name == "electron" + suffix:
                name = "OpenMail" + suffix
            write(
                name,
                source.read(item),
                bool(item.external_attr >> 16 & 0o111) or name.endswith(".exe"),
            )
        write("LICENSE-OpenMail", (root / "LICENSE").read_bytes())
        write("resources/OpenMailEngine" + suffix, engine.read_bytes(), True)
        write("resources/app/main.cjs", (root / "desktop/electron/main.cjs").read_bytes())
        write("resources/app/launch.html", launch.encode())
        write("resources/app/icon.png", (root / "web/public/apple-touch-icon.png").read_bytes())
        write("resources/app/package.json", b'{"name":"OpenMail","main":"main.cjs"}')
    if system == "linux":
        build_deb(root, archive)


def build_deb(root, archive):
    deb = archive.with_suffix(".deb")
    version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"].replace(
        "a", "~alpha"
    )
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp) / "package"

        def put(name, text, mode=0o644):
            file = stage / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
            file.chmod(mode)

        (stage / "opt").mkdir(parents=True)
        subprocess.run(["unzip", "-q", archive, "-d", stage / "opt"], check=True)
        put(
            "DEBIAN/control",
            f"""Package: openmail
Version: {version}
Architecture: amd64
Maintainer: NESHTAT OpenMail <openmail@users.noreply.invalid>
Depends: libc6 (>= 2.39), libgtk-3-0t64, libnss3, libasound2t64, libgbm1, libxss1, libxtst6, libnotify4
Description: OpenMail desktop mail client
""",
        )
        put(
            "usr/share/applications/openmail.desktop",
            """[Desktop Entry]
Type=Application
Name=OpenMail
Exec=/opt/OpenMail/OpenMail
Icon=/opt/OpenMail/resources/app/icon.png
Categories=Network;Email;
Terminal=false
""",
        )
        put(
            "etc/apparmor.d/openmail",
            """abi <abi/4.0>,
include <tunables/global>
profile openmail /opt/OpenMail/OpenMail flags=(unconfined) {
  userns,
}
""",
        )
        put(
            "DEBIAN/postinst",
            """#!/bin/sh
set -e
if [ "$1" = configure ] && command -v aa-enabled >/dev/null && aa-enabled --quiet; then
    apparmor_parser -r /etc/apparmor.d/openmail
fi
""",
            0o755,
        )
        put(
            "DEBIAN/prerm",
            """#!/bin/sh
set -e
if [ "$1" = remove ] && command -v aa-enabled >/dev/null && aa-enabled --quiet; then
    apparmor_parser -R /etc/apparmor.d/openmail || true
fi
""",
            0o755,
        )
        subprocess.run(
            ["dpkg-deb", "--root-owner-group", "-Zgzip", "--build", stage, deb], check=True
        )
    digest = hashlib.sha256(deb.read_bytes()).hexdigest()
    deb.with_suffix(".deb.sha256").write_text(f"{digest}  {deb.name}\n")
