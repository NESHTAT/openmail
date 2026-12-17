"""Package the verified Chromium runtime alongside the managed Python engine."""

import hashlib
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

VERSION = "45.8.1"
DIGESTS = {
    "linux": "d481723fa62485b11f9fb475f8d22b4d5646f39a500d4b4767f105c98140ed97",
    "win32": "79952d052efe63056a11e868b1261585222a2bad42591d92ee90e7c0e10d1178",
}


def build_window(root, archive, engine, system):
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
        write("resources/app/icon.png", (root / "web/public/apple-touch-icon.png").read_bytes())
        write("resources/app/package.json", b'{"name":"OpenMail","main":"main.cjs"}')
