"""Confirmed events use local wall time, including in the iCalendar export."""

import secrets
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from .auth import user
from .db import accounts, engine, events, memory, messages
from .memory import entries

router = APIRouter(prefix="/api/calendar")


class Event(BaseModel, extra="forbid", str_strip_whitespace=True):
    title: str = Field(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f]+$")
    day: date
    clock: str | None = Field(default=None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    minutes: int = Field(default=30, ge=1, le=1440)
    kind: Literal["meeting", "task", "reply"]
    state: Literal["active", "done"] = "active"


def calendar_rows(owner, box):
    return (
        select(events, messages.c.subject)
        .select_from(events.join(messages).join(accounts))
        .where(accounts.c.owner == owner, messages.c.account == box)
        .order_by(events.c.day, events.c.clock.asc().nullsfirst(), events.c.id)
    )


def check_box(db, owner, box):
    if not db.scalar(select(accounts.c.id).where(accounts.c.owner == owner, accounts.c.id == box)):
        raise HTTPException(404)


@router.get("/{box}")
def list_events(box: str, u=Depends(user)):
    with engine.connect() as db:
        check_box(db, u.id, box)
        return [dict(row) for row in db.execute(calendar_rows(u.id, box)).mappings()]


@router.post("/add/{message}")
def create(message: str, b: Event, u=Depends(user)):
    with engine.begin() as db:
        if not db.scalar(
            select(messages.c.id)
            .join(accounts)
            .where(messages.c.id == message, accounts.c.owner == u.id)
            .with_for_update(of=messages)
        ):
            raise HTTPException(404)
        uid = secrets.token_hex(16)
        db.execute(
            events.insert().values(id=uid, message=message, revision=1, **b.model_dump(mode="json"))
        )
        return uid


@router.post("/{action}/{uid}")
def change(
    action: Literal["edit", "delete"],
    uid: str,
    revision: int = Query(ge=1),
    b: Event | None = None,
    u=Depends(user),
):
    if (action == "delete") != (b is None):
        raise HTTPException(422)
    with engine.begin() as db:
        guard = (events.c.id == uid) & events.c.message.in_(
            select(messages.c.id).join(accounts).where(accounts.c.owner == u.id)
        )
        stmt = (
            events.delete()
            if b is None
            else events.update().values(revision=revision + 1, **b.model_dump(mode="json"))
        )
        if not db.execute(stmt.where(guard, events.c.revision == revision)).rowcount:
            if db.scalar(select(events.c.id).where(guard)):
                raise HTTPException(409, "Событие изменилось. Откройте его заново.")
            raise HTTPException(404)


def fold(line):
    # RFC 5545 limits physical lines to 75 octets, including continuation spaces.
    parts = []
    size = 0
    for char in line:
        length = len(char.encode())
        if size + length > 75:
            parts.append("\r\n ")
            size = 1
        parts.append(char)
        size += length
    return "".join(parts)


def component(uid, revision, title, day, stamp, clock=None, minutes=30):
    title = (
        title.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )
    start = day.replace("-", "")
    timing = [f"DTSTART;VALUE=DATE:{start}", "DURATION:P1D"]
    if clock:
        timing = [f"DTSTART:{start}T{clock.replace(':', '')}00", f"DURATION:PT{minutes}M"]
    return [
        "BEGIN:VEVENT",
        f"UID:{uid}@openmail.invalid",
        f"DTSTAMP:{stamp}",
        f"SEQUENCE:{revision - 1}",
        *timing,
        "SUMMARY:" + title,
        "END:VEVENT",
    ]


@router.get("/{box}/export.ics")
def export_calendar(
    box: str, month: str = Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"), u=Depends(user)
):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NESHTAT//OpenMail//RU"]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    with engine.connect() as db:
        check_box(db, u.id, box)
        for event in db.execute(
            calendar_rows(u.id, box).where(
                events.c.state == "active", events.c.day.startswith(month)
            )
        ):
            lines.extend(
                component(
                    event.id,
                    event.revision,
                    event.title,
                    event.day,
                    stamp,
                    event.clock,
                    event.minutes,
                )
            )
        for note in db.execute(
            entries(u.id, box).where(memory.c.state == "active", memory.c.due.startswith(month))
        ):
            lines.extend(component(note.id, note.revision, note.note, note.due, stamp))
    lines.append("END:VCALENDAR")
    return Response(
        "\r\n".join(map(fold, lines)) + "\r\n",
        media_type="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="OpenMail-{month}.ics"'},
    )
