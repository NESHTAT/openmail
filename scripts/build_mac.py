"""Wrap the frozen local engine in an AppKit application."""

import plistlib
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

from package_release import private_markers
from PIL import Image, ImageDraw


def icon(root, resources, folder):
    icons = folder / "OpenMail.iconset"
    icons.mkdir()
    mark = Image.open(root / "web/public/apple-touch-icon.png").convert("RGBA")
    image = Image.new("RGBA", (1024, 1024))
    ImageDraw.Draw(image).rounded_rectangle((90, 90, 934, 934), radius=195, fill="white")
    image.paste(mark.resize((690, 690), Image.Resampling.NEAREST), (167, 167))
    for size in (16, 32, 128, 256, 512):
        for scale, suffix in [(1, ""), (2, "@2x")]:
            image.resize((size * scale,) * 2, Image.Resampling.LANCZOS).save(
                icons / f"icon_{size}x{size}{suffix}.png"
            )
    subprocess.run(["iconutil", "-c", "icns", icons, "-o", resources / "OpenMail.icns"], check=True)


def build_mac(root: Path, engine: Path):
    version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    with tempfile.TemporaryDirectory(dir=root / "dist") as temp:
        folder = Path(temp)
        bundle = folder / "OpenMail.app"
        contents = bundle / "Contents"
        for name in ("Helpers", "Resources", "MacOS"):
            (contents / name).mkdir(parents=True)
        shutil.copy2(engine, contents / "Helpers/OpenMailEngine")
        icon(root, contents / "Resources", folder)
        for frame in ("rest", "wave", "blink"):
            with Image.open(root / f"desktop/mac/pixel-{frame}.png") as sprite:
                sprite.resize((88, 88), Image.Resampling.NEAREST).save(
                    contents / f"Resources/pixel-{frame}.png"
                )
        info = dict(
            CFBundleName="OpenMail",
            CFBundleIdentifier="ru.neshtat.openmail",
            CFBundleExecutable="OpenMail",
            CFBundlePackageType="APPL",
            CFBundleIconFile="OpenMail.icns",
            CFBundleDevelopmentRegion="ru",
            CFBundleShortVersionString=version.split("a")[0],
            CFBundleVersion=version.split("a")[-1],
            LSMinimumSystemVersion="13.0",
            LSMultipleInstancesProhibited=True,
            NSHighResolutionCapable=True,
            NSAppTransportSecurity=dict(NSAllowsLocalNetworking=True),
        )
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
        subprocess.run(
            [
                "swiftc",
                "-swift-version",
                "6",
                "-target",
                "arm64-apple-macos13.0",
                "-O",
                *sorted((root / "desktop/mac").glob("*.swift")),
                "-o",
                contents / "MacOS/OpenMail",
            ],
            check=True,
        )
        subprocess.run(["codesign", "--force", "--sign", "-", bundle], check=True)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", bundle], check=True)
        for path in contents.rglob("*"):
            if not path.is_file():
                continue
            data = path.read_bytes().lower()
            if any(marker in data for marker in private_markers()):
                raise ValueError(f"Local identity in {path.name}")
        target = root / "dist/OpenMail.app"
        if target.exists():
            if target.is_symlink() or not (target / "Contents/Helpers/OpenMailEngine").is_file():
                raise ValueError("Unexpected application directory")
            shutil.rmtree(target)
        bundle.rename(target)
        return target
