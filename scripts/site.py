"""Assemble an explicit allowlist of public files, without publishing."""

import argparse
import json
import os
import re
from html import escape, unescape
from pathlib import Path
from shutil import copyfile, rmtree

parser = argparse.ArgumentParser()
parser.add_argument("--repository", default="NESHTAT/openmail")
parser.add_argument("--released", action="store_true")
parser.add_argument("--tag")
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
            ("Linux", "Ubuntu 24.04 · x64", "Linux-x86_64", "deb"),
        ]
        links = (
            f'<div class="release-version">OpenMail {args.tag[1:]}</div>'
            '<div class="downloads">'
            + "".join(
                f'<a data-system="{system}" href="{url}/releases/download/{args.tag}/OpenMail-{name}.{ext}"><b>{system}</b><span>{arch} · {ext.upper()}</span></a>'
                for system, arch, name, ext in platforms
            )
            + "</div>"
        )
    html = html.replace(
        '<strong id="release">Приложение готовится к выпуску</strong>',
        links
        + f'<a href="{url}/releases" target="_blank" rel="noopener noreferrer">Все версии на GitHub</a>',
    )
    if f'href="{url}/releases"' not in html:
        raise ValueError("Missing release link")
translations = json.loads((root / "site/en.json").read_text(encoding="utf-8"))


def translate(match):
    text = match[0]
    if not re.search("[А-Яа-яЁё]", text):
        return text
    key = " ".join(unescape(text).split())
    if key not in translations:
        raise ValueError(f"Missing English translation: {key}")
    return text.replace(text.strip(), escape(translations[key]))


# Translate text nodes and accessible labels in the shared static template.
english = re.sub(
    r'(?<=>)[^<]+|(?<=aria-label=")[^"]+|(?<=alt=")[^"]+|(?<=content=")[^"]+', translate, html
)
html = html.replace(
    "{{LANGUAGE_LINK}}",
    '<a class="language" href="en.html" hreflang="en" lang="en" aria-label="English">EN</a>',
)
english = english.replace('<html lang="ru">', '<html lang="en">').replace(
    "{{LANGUAGE_LINK}}",
    '<a class="language" href="./" hreflang="ru" lang="ru" aria-label="Русский">RU</a>',
)
if 'aria-label="Русский"' not in english:
    raise ValueError("Missing language switch")
for name, content in [
    ("index.html", html),
    ("en.html", english),
    ("site.js", (out / "site.js").read_text()),
    ("site.css", (out / "site.css").read_text()),
]:
    if re.search(r"[\u2190-\u21ff\u2794-\u27bf\u27f0-\u27ff\u2900-\u297f]", unescape(content)):
        raise ValueError(f"Arrows are not allowed on the site: {name}")
(out / "index.html").write_text(html, encoding="utf-8")
(out / "en.html").write_text(english, encoding="utf-8")
fonts = root / "web/node_modules/@fontsource-variable/inter"
copyfile(fonts.parent / "manrope/files/manrope-latin-wght-normal.woff2", out / "manrope.woff2")
for name in ["latin", "cyrillic"]:
    copyfile(fonts / f"files/inter-{name}-wght-normal.woff2", out / f"{name}.woff2")
copyfile(fonts / "LICENSE", out / "Inter-LICENSE")
