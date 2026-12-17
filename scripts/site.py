"""Assemble an explicit allowlist of public files, without publishing."""

import argparse
import json
import os
import re
from pathlib import Path
from shutil import copyfile, rmtree

parser = argparse.ArgumentParser()
parser.add_argument("--repository", default="NESHTAT/openmail")
parser.add_argument("--released", action="store_true")
parser.add_argument("--tag")
parser.add_argument("--release-json", type=Path)
args = parser.parse_args()
repo = args.repository
if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]*/[a-zA-Z0-9][a-zA-Z0-9._-]*", repo):
    parser.error("Expected OWNER/REPO")
owner, project = repo.split("/")
base = os.getenv("OPENMAIL_PAGES_URL") or f"https://{owner.lower()}.github.io/{project}"
if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?:/[\w.-]+)*/?", base):
    parser.error("Expected a public HTTPS site URL")

root = Path(__file__).resolve().parents[1]
out = root / "site/dist"
if out.parent.is_symlink() or out.is_symlink():
    raise ValueError("Unexpected site link")
if out.exists():
    rmtree(out)
out.mkdir()
for name in [
    "site/site.css",
    "site/site.js",
    "site/neshtat.svg",
    "site/openmail.png",
    "site/arc.webp",
    "site/layers.webp",
    "site/sphere.webp",
    "site/loop.webp",
    "web/public/mark.svg",
    "web/public/openmail.svg",
    "web/public/brand.css",
    "web/public/Manrope-LICENSE",
    "web/public/apple-touch-icon.png",
    "docs/workspace.png",
    "docs/projects.png",
    "docs/search.png",
    "docs/compose.png",
    "docs/menu-bar.png",
    "docs/workspace-dark.png",
    "docs/mobile.png",
    "docs/mobile-reader.png",
    "docs/ARCHITECTURE.md",
    "docs/SECURITY_MODEL.md",
    "LICENSE",
]:
    if (root / name).resolve() != root / name:
        raise ValueError("Unexpected public asset link")
    copyfile(root / name, out / Path(name).name)
html = (root / "site/index.html").read_text(encoding="utf-8")
url = "https://github.com/" + repo
html = html.replace('href="https://github.com/"', f'href="{url}"')
html = html.replace("{{SITE_URL}}", base.rstrip("/"))
if args.released:
    links = ""
    if args.tag:
        if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z]+\.[0-9]+)?", args.tag):
            parser.error("Invalid release tag")
        platforms = [
            ("macOS", "Apple Silicon", "macOS-arm64", "dmg"),
            ("Windows", "x64", "Windows-x86_64", "zip"),
            ("Linux", "x64", "Linux-x86_64", "zip"),
        ]
        links = (
            f'<div class="release-version">OpenMail {args.tag[1:]}</div>'
            '<div class="downloads">'
            + "".join(
                f'<a href="{url}/releases/download/{args.tag}/OpenMail-{name}.{ext}"><b>{system}</b><span>{arch} · {ext.upper()}</span></a>'
                for system, arch, name, ext in platforms
            )
            + "</div>"
        )
        if args.release_json:
            release = json.loads(args.release_json.read_text(encoding="utf-8"))
            if release["tag_name"] != args.tag:
                parser.error("Release metadata does not match tag")
            digests = {a["name"]: a.get("digest") for a in release["assets"]}
            links += '<details class="checksums"><summary>Проверить файлы по SHA-256</summary>'
            for system, _, name, ext in platforms:
                filename = f"OpenMail-{name}.{ext}"
                digest = digests.get(filename) or ""
                if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                    parser.error(f"Missing or invalid SHA-256 for {filename}")
                links += (
                    f"<div><b>{system} · {ext.upper()}</b>"
                    f'<button type="button" class="copy-button" aria-live="polite" '
                    f'aria-label="Скопировать SHA-256 для {system}">Скопировать</button>'
                    f"<code>{digest[7:]}</code></div>"
                )
            links += "</details>"
    html = html.replace(
        '<strong id="release">Приложение готовится к выпуску</strong>',
        links
        + f'<a href="{url}/releases" target="_blank" rel="noopener noreferrer">Все версии и контрольные суммы</a>',
    )
    if f'href="{url}/releases"' not in html:
        raise ValueError("Missing release link")
(out / "index.html").write_text(html, encoding="utf-8")
fonts = root / "web/node_modules/@fontsource-variable/inter"
copyfile(fonts.parent / "manrope/files/manrope-latin-wght-normal.woff2", out / "manrope.woff2")
for name in ["latin", "cyrillic"]:
    copyfile(fonts / f"files/inter-{name}-wght-normal.woff2", out / f"{name}.woff2")
copyfile(fonts / "LICENSE", out / "Inter-LICENSE")
