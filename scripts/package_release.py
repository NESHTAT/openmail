"""Build a scanned source archive from the reviewed public manifest."""

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path
from shutil import copyfile, which
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
NAME = "openmail-0.1.0-alpha.30"
SCANNER = "ghcr.io/gitleaks/gitleaks@sha256:cdbb7c955abce02001a9f6c9f602fb195b7fadc1e812065883f695d1eeaba854"


def scan(directory):
    if which("gitleaks"):
        subprocess.run(["gitleaks", "dir", "--redact", str(directory)], check=True)
        return
    if os.getenv("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Install Gitleaks before creating a release")
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "-v",
            f"{directory}:/src:ro",
            SCANNER,
            "dir",
            "--redact",
            "/src",
        ],
        check=True,
    )


def build():
    files = (ROOT / "scripts/public-files.txt").read_text().splitlines()
    if len(files) != len(set(files)) or (ROOT / "dist").is_symlink():
        raise ValueError("Invalid release inputs")
    with tempfile.TemporaryDirectory(dir=ROOT / "dist") as temp:
        stage = Path(temp) / NAME
        paths = []
        for name in sorted(filter(None, files)):
            path = ROOT / name
            if (
                Path(name).is_absolute()
                or path.resolve() != path
                or not path.resolve().is_relative_to(ROOT)
                or set(Path(name).parts) & {".git", "secrets", "backups", "exports", ".venv"}
            ):
                raise ValueError(f"Unexpected link: {name}")
            if not path.is_file():
                raise ValueError(f"Missing public file: {name}")
            if path.name != ".env.example" and (
                path.name.startswith(".env")
                or path.suffix
                in {".pem", ".key", ".sqlite", ".db", ".sql", ".eml", ".mbox", ".env"}
            ):
                raise ValueError(f"Unexpected private file: {name}")
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(path, target)
            data = target.read_bytes().lower()
            if any(value in data for value in private_markers()):
                raise ValueError(f"Local identity in {name}")
            paths.append(target)
        if not (stage / ".env.example").is_file() or not (stage / "scripts/start.py").is_file():
            raise ValueError("Incomplete installation")
        scan(stage)
        archive = ROOT / "dist" / f"{NAME}.zip"
        with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
            for path in paths:
                info = ZipInfo(path.relative_to(temp).as_posix())
                info.create_system = 3
                info.external_attr = (
                    0o100755 if path.suffix == ".sh" or path.name == "pre-push" else 0o100644
                ) << 16
                bundle.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n")
        print(f"{archive.name}: {len(paths)} files, SHA256 {digest}")


def private_markers():
    home = Path.home()
    values = {str(ROOT)}
    # Prebuilt libraries may contain GitHub's shared build account (e.g. Pillow).
    # Always check the full checkout path, even on a hosted runner.
    hosted = os.getenv("RUNNER_ENVIRONMENT") == "github-hosted" and str(home) in {
        "/Users/runner",
        "/home/runner",
        r"C:\Users\runneradmin",
    }
    if not hosted:
        values.add(str(home))
        if len(home.name) >= 8:
            values.add(home.name)
    return [s.lower().encode() for s in values if len(s) > 4]


if __name__ == "__main__":
    (ROOT / "dist").mkdir(exist_ok=True)
    build()
