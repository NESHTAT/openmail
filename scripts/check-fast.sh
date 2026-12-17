#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/.venv:$PATH"
uv run --locked ruff check backend tests scripts migrations
uv run --locked ruff format --check backend tests scripts migrations
uv run --locked pytest -q
npm --prefix web run build
python3 scripts/site.py
python3 scripts/package_release.py
python3 -c 'from scripts.package_release import scan, ROOT; scan(ROOT / "site/dist")'
