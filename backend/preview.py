"""Transient previews. Never serve an attachment as a navigable resource."""

import base64
import csv
from io import StringIO

from . import sandbox
from .documents import IMAGES, MAX_FILE, MAX_TEXT


def dimensions(kind, data):
    def number(pos, n=2):
        if pos + n > len(data):
            raise ValueError()
        return int.from_bytes(data[pos : pos + n], "big")

    if kind == "png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") or b"acTL" in data:
            raise ValueError()
        return number(16, 4), number(20, 4)
    if not data.startswith(b"\xff\xd8"):
        raise ValueError()
    pos = 2
    while pos + 4 <= len(data) and data[pos] == 255:
        marker = data[pos + 1]
        size = number(pos + 2)
        if size < 2 or pos + 2 + size > len(data) or marker in (0xDA, 0xD9):
            break
        if marker in (0xC0, 0xC1, 0xC2) and size >= 8:
            return number(pos + 7), number(pos + 5)
        pos += size + 2
    raise ValueError()


def preview(kind, data):
    if not 0 < len(data) <= MAX_FILE:
        raise ValueError()
    if kind in IMAGES:
        w, h = dimensions(kind, data)
        if not w or not h or max(w, h) > 8192 or w * h > 12_000_000:
            raise ValueError()
        return dict(
            image="data:image/"
            + IMAGES[kind].lower()
            + ";base64,"
            + base64.b64encode(data).decode()
        )
    if kind in ("pdf", "docx", "xlsx"):
        return dict(text=sandbox.request(kind, data), extracted=True)
    if kind not in ("txt", "csv") or b"\0" in data:
        raise ValueError()
    text = data.decode("utf-8-sig")
    if kind == "txt":
        return dict(text=text[:MAX_TEXT], truncated=len(text) > MAX_TEXT)
    counts = dict.fromkeys(",;\t", 0)
    quoted = False
    for char in text:
        if char == '"':
            quoted = not quoted
        elif not quoted:
            if char in "\r\n":
                break
            if char in counts:
                counts[char] += 1
    delimiter = max(counts, key=counts.get)
    rows = []
    remaining = MAX_TEXT
    try:
        for row in csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True):
            if not row:
                continue
            remaining -= sum(map(len, row))
            if len(rows) >= 200 or remaining < 0 or len(row) > 30:
                if not rows:
                    raise ValueError()
                return dict(rows=rows, truncated=True)
            rows.append(row)
    except csv.Error:
        raise ValueError() from None
    if not rows:
        raise ValueError()
    return dict(rows=rows)
