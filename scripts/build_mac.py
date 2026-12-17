"""Wrap the frozen local engine in an AppKit application."""

import hashlib
import plistlib
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

from package_release import private_markers
from PIL import Image, ImageDraw

SPARKLE_SHA = "34940e60a4f8a0b1c3bcbb8a6ecc15a0708b55d0b667e9a3bfc732df354bb89e"
PUBLIC_KEY = "rxfID9NJxkUOZ5BoGo7KEpUzrO2PcmNjUWirerQTRt8="


def sparkle(dist, folder):
    archive = dist / "Sparkle-2.11.0.tar.xz"
    if not archive.exists():
        url = "https://github.com/sparkle-project/Sparkle/releases/download/2.11.0/"
        subprocess.run(
            ["curl", "-fsSL", "--retry", "3", url + archive.name, "-o", archive], check=True
        )
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SPARKLE_SHA:
        raise ValueError("Invalid Sparkle distribution")
    subprocess.run(
        [
            "tar",
            "xf",
            archive,
            "-C",
            folder,
            "./Sparkle.framework",
            "./LICENSE",
            "./bin/sign_update",
            "./bin/generate_keys",
        ],
        check=True,
    )
    subprocess.run(
        ["codesign", "--verify", "--deep", "--strict", folder / "Sparkle.framework"], check=True
    )


def dmg(app):
    image = app.parent / "OpenMail-macOS-arm64.dmg"
    with tempfile.TemporaryDirectory() as temp:
        source = Path(temp) / "install"
        shutil.copytree(app, source / app.name, symlinks=True)
        (source / "Applications").symlink_to("/Applications")
        subprocess.run(
            [
                "hdiutil",
                "create",
                "-ov",
                "-format",
                "UDZO",
                "-fs",
                "HFS+",
                "-volname",
                "OpenMail",
                "-srcfolder",
                source,
                image,
            ],
            check=True,
        )
        mount = Path(temp) / "volume"
        subprocess.run(
            ["hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image], check=True
        )
        try:
            subprocess.run(
                ["codesign", "--verify", "--deep", "--strict", mount / app.name], check=True
            )
            if (mount / "Applications").readlink() != Path("/Applications"):
                raise ValueError("Missing Applications link")
        finally:
            subprocess.run(["hdiutil", "detach", mount], check=True)
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    image.with_suffix(".dmg.sha256").write_text(f"{digest}  {image.name}\n")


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


def build_mac(root: Path, engine: Path, launch: str):
    version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    with tempfile.TemporaryDirectory(dir=root / "dist") as temp:
        folder = Path(temp)
        bundle = folder / "OpenMail.app"
        contents = bundle / "Contents"
        for name in ("Helpers", "Resources", "MacOS"):
            (contents / name).mkdir(parents=True)
        shutil.copy2(engine, contents / "Helpers/OpenMailEngine")
        sparkle(root / "dist", folder)
        frameworks = contents / "Frameworks"
        frameworks.mkdir()
        (folder / "Sparkle.framework").rename(frameworks / "Sparkle.framework")
        shutil.copyfile(folder / "LICENSE", contents / "Resources/Sparkle-LICENSE")
        icon(root, contents / "Resources", folder)
        (contents / "Resources/launch.html").write_text(launch)
        for frame in ("rest", "wave", "blink"):
            with Image.open(root / f"web/public/pixel-{frame}.png") as sprite:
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
            SUFeedURL="https://openmail.neshtat.ru/appcast.xml",
            SUPublicEDKey=PUBLIC_KEY,
            SURequireSignedFeed=True,
            SUVerifyUpdateBeforeExtraction=True,
            SUAllowsAutomaticUpdates=False,
            SUEnableAutomaticChecks=False,
            SUEnableSystemProfiling=False,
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
                "-F",
                frameworks,
                "-Xlinker",
                "-rpath",
                "-Xlinker",
                "@executable_path/../Frameworks",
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
