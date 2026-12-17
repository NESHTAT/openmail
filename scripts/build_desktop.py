"""Build a native ZIP for the current host, including the compiled UI."""

import base64
import hashlib
import importlib
import io
import platform
import subprocess
import sys
import sysconfig
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from package_release import private_markers
from PyInstaller.archive.readers import CArchiveReader


def verify_runtime(executable):
    markers = private_markers()

    def check(name, data):
        blob = data.lower()
        if any(s in blob or s.decode().encode("utf-16le") in blob for s in markers):
            raise ValueError(f"Local build identity detected in {name}")

    check("launcher", executable.read_bytes())
    archive = CArchiveReader(str(executable))
    for name in archive.toc:
        if name.lower().endswith((".env", ".key", ".sqlite", ".db", ".eml", ".mbox", ".map")):
            raise ValueError("Unexpected private file in application")
        data = archive.extract(name)
        check(name, name.encode() + data)
        if name.lower().endswith(".pyz"):
            modules = archive.open_embedded_archive(name)
            for key in modules.toc:
                check(key, modules.extract(key, raw=True) or b"")
        elif name.endswith(".zip"):
            with ZipFile(io.BytesIO(data)) as nested:
                for entry in nested.namelist():
                    check(entry, nested.read(entry))


def public_sysconfig(work):
    # Relocatable Python installs can embed the builder's home in build_time_vars.
    if sys.platform == "win32":
        return []
    name = sysconfig._get_sysconfigdata_name()
    values = importlib.import_module(name).build_time_vars
    clean = {
        k: v.replace(sys.base_prefix, "/usr/local").replace(str(Path.home()), "/opt/build")
        if isinstance(v, str)
        else v
        for k, v in values.items()
    }
    hooks = work / "hooks"
    pre = hooks / "pre_find_module_path"
    pre.mkdir(parents=True, exist_ok=True)
    (hooks / f"{name}.py").write_text(f"build_time_vars = {clean!r}\n", encoding="utf-8")
    (pre / f"hook-{name}.py").write_text(
        f"def pre_find_module_path(api):\n    api.search_dirs = [{str(hooks)!r}]\n",
        encoding="utf-8",
    )
    return ["--additional-hooks-dir", str(hooks)]


root = Path(__file__).resolve().parents[1]
dist = root / "dist"
work = dist / "build"
work.mkdir(exist_ok=True, parents=True)
if not (root / "web/dist/index.html").is_file():
    sys.exit("Run npm --prefix web run build first")
assets = [
    "alembic.ini:.",
    "migrations/env.py:migrations",
    "backend/demo-scan.jpg:backend",
    "web/dist:web/dist",
]
assets.extend(
    f"migrations/versions/{p.name}:migrations/versions"
    for p in (root / "migrations/versions").glob("*.py")
)
subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--bootloader-ignore-signals",
        "--clean",
        "--noconfirm",
        "--name",
        "OpenMail",
        *public_sysconfig(work),
        "--paths",
        str(root),
        "--specpath",
        str(work),
        "--workpath",
        str(work),
        "--distpath",
        str(dist),
        "--hidden-import",
        "uvicorn.protocols.http.h11_impl",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "uvicorn.loops.asyncio",
        "--hidden-import",
        "email_validator",
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "psycopg",
        *(arg for item in assets for arg in ("--add-data", str(root / item))),
        "scripts/desktop.py",
    ],
    cwd=root,
    check=True,
)
system = {"Darwin": "macOS"}.get(platform.system(), platform.system())
arch = platform.machine().lower().replace("amd64", "x86_64")
archive = dist / f"OpenMail-{system}-{arch}.zip"
exe = "OpenMail.exe" if system == "Windows" else "OpenMail"
verify_runtime(dist / exe)
# The same first frame before the server starts and while React loads the session.
page = (root / "web/index.html").read_text()
body = page[page.index('<div id="launch"') : page.index('<script type="module"')]
for frame in ("rest", "wave", "blink"):
    sprite = f"pixel-{frame}.png"
    encoded = base64.b64encode((root / "web/public" / sprite).read_bytes()).decode()
    body = body.replace("/" + sprite, "data:image/png;base64," + encoded)
css = (root / "web/public/launch.css").read_text()
launch = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>OpenMail</title><style>{css}</style><body>{body}</body></html>"""
if system == "macOS":
    from build_mac import build_mac, dmg

    app = build_mac(root, dist / exe, launch)
    dmg(app)
    files = [
        (p, p.relative_to(dist).as_posix())
        for p in sorted(app.rglob("*"))
        if p.is_file() or p.is_symlink()
    ]
    with ZipFile(archive, "w", ZIP_DEFLATED) as out:
        for path, name in [*files, (root / "LICENSE", "LICENSE")]:
            mode = 0o100755 if path.stat().st_mode & 0o111 else 0o100644
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = (0o120777 if path.is_symlink() else mode) << 16
            data = str(path.readlink()).encode() if path.is_symlink() else path.read_bytes()
            out.writestr(info, data, compress_type=ZIP_DEFLATED)
else:
    from build_window import build_window

    build_window(root, archive, dist / exe, sys.platform, launch)
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", newline="\n")
print(archive.name, digest)
