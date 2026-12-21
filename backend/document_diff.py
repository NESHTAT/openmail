"""Bounded comparison of already extracted text, not a document parser."""

import re
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from datetime import date

from .search import AMOUNT

_DATE = re.compile(r"(?<!\d)(\d{2})\.(\d{2})\.(\d{4})(?!\d)")
_LINE_LIMIT = 220


def _values(pattern, text):
    values = Counter()
    for match in pattern.finditer(text):
        if pattern is AMOUNT:
            # AMOUNT ignores signed amounts but may otherwise match a trailing
            # group of digits in "-50 000 ₽" as an independent amount.
            i = match.start()
            while i and text[i - 1] in " \u00a0\u202f":
                i -= 1
            if i and (text[i - 1].isdigit() or text[i - 1] in "-−+"):
                continue
        if pattern is _DATE:
            try:
                date(int(match[3]), int(match[2]), int(match[1]))
            except ValueError:
                continue
        values[match[0]] += 1
    return values


def _summary(label, values):
    parts = []
    for value, count in values.items():
        if len(parts) == 5:
            parts.append("…")
            break
        parts.append(value if count == 1 else f"{value} ×{count}")
    return label + ": " + ", ".join(parts)


def _anchors(old, new):
    """Keep ordered matches, pairing repeated lines by occurrence to bound work."""
    positions = defaultdict(deque)
    for j, line in enumerate(new):
        positions[line].append(j)
    tails, ends, previous = [], [], {}
    for i, line in enumerate(old):
        candidates = positions.get(line)
        if not candidates:
            continue
        j = candidates.popleft()
        k = bisect_left(tails, j)
        previous[i] = (j, ends[k - 1] if k else None)
        if k == len(tails):
            tails.append(j)
            ends.append(i)
        else:
            tails[k] = j
            ends[k] = i
    left, right = set(), set()
    cursor = ends[-1] if ends else None
    while cursor is not None:
        left.add(cursor)
        j, cursor = previous[cursor]
        right.add(j)
    return left, right


def _excerpt(line, other):
    if len(line) <= _LINE_LIMIT:
        return line
    # Centre on the first difference rather than hiding a changed middle clause.
    prefix = 0
    for a, b in zip(line, other, strict=False):
        if a != b:
            break
        prefix += 1
    start = min(max(0, prefix - 80), len(line) - 210)
    end = start + 210
    return ("[…] " if start else "") + line[start:end] + (" […]" if end < len(line) else "")


def _quotes(label, lines, others):
    parts = [label + ":"]
    for i, (number, text) in enumerate(lines):
        if len(parts) > 4:
            parts.append("…")
            break
        excerpt = _excerpt(text, others[i][1] if i < len(others) else "")
        length = f" (символов: {len(text)})" if len(text) > _LINE_LIMIT else ""
        parts.append(f"Строка {number}{length}: «{excerpt}»")
    return "\n".join(parts)


def compare_text(old: str, new: str) -> str:
    before, after = old.splitlines(), new.splitlines()
    if before == after:
        return "Извлечённый текст совпадает. Оформление и изображения не сравнивались."
    sections = []
    for label, pattern in (("Суммы", AMOUNT), ("Даты", _DATE)):
        a, b = _values(pattern, old), _values(pattern, new)
        if removed := a - b:
            sections.append(_summary(label + " — убрано", removed))
        if added := b - a:
            sections.append(_summary(label + " — добавлено", added))
    if Counter(before) == Counter(after):
        sections.append("Изменился порядок строк.")
    left, right = _anchors(before, after)
    removed_lines = [(i + 1, line) for i, line in enumerate(before) if i not in left]
    added_lines = [(i + 1, line) for i, line in enumerate(after) if i not in right]
    if removed_lines:
        sections.append(_quotes("Было", removed_lines, added_lines))
    if added_lines:
        sections.append(_quotes("Стало", added_lines, removed_lines))
    if any(len(text) > _LINE_LIMIT for _, text in removed_lines[:4] + added_lines[:4]):
        sections.append("Длинные строки сокращены. В пропущенных фрагментах возможны изменения.")
    sections.append("Проверьте условия по оригиналам. Это не юридическая оценка.")
    return "\n".join(sections)
