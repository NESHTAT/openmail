"""Reversible mailbox actions. No network operations."""

import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from .auth import user
from .db import accounts as a
from .db import engine
from .db import messages as m

router = APIRouter(prefix="/api/organize")


class Folder(BaseModel, extra="forbid", str_strip_whitespace=True):
    id: str | None = None
    before: str | None = None
    name: str | None = Field(default=None, min_length=1, max_length=48, pattern=r"^[^\x00-\x1f]+$")


class Change(BaseModel, extra="forbid"):
    id: str = Field(min_length=1, max_length=64)
    revision: int = Field(ge=0, lt=2**63 - 1, strict=True)
    folder: str | None = None
    unread: Literal[0, 1] | None = None


class Batch(BaseModel, extra="forbid"):
    items: list[Change] = Field(min_length=1, max_length=500)


def conflict():
    return HTTPException(409, "Письма или папки изменились. Обновите список и повторите выбор.")


@router.post("/folders/{box}")
def folder(box: str, b: Folder, u=Depends(user)):
    with engine.begin() as db:
        # Serialize folder deletion with moves, including on SQLite.
        if not db.execute(
            a.update()
            .where(a.c.id == box, a.c.owner == u.id)
            .values(local_folders=a.c.local_folders)
        ).rowcount:
            raise HTTPException(404)
        names = dict(db.scalar(select(a.c.local_folders).where(a.c.id == box)) or {})
        if b.id is None:
            if not b.name or len(names) >= 40:
                raise HTTPException(422, "Укажите имя папки. В ящике может быть до 40 своих папок.")
            key = "local:" + secrets.token_hex(8)
        else:
            key = b.id
            if key not in names or names[key] != b.before:
                raise conflict()
        if b.name:
            if any(k != key and name.casefold() == b.name.casefold() for k, name in names.items()):
                raise HTTPException(409, "Папка с таким именем уже есть.")
            names[key] = b.name
        else:
            del names[key]
            db.execute(
                m.update()
                .where(m.c.account == box, m.c.local_folder == key)
                .values(local_folder=None, local_revision=m.c.local_revision + 1)
            )
        db.execute(a.update().where(a.c.id == box).values(local_folders=names))
    return {"id": key}


@router.post("")
def apply(b: Batch, u=Depends(user)):
    items = {item.id: item for item in b.items}
    if len(items) != len(b.items):
        raise HTTPException(422, "Письмо выбрано дважды.")
    with engine.begin() as db:
        boxes = select(m.c.account).where(m.c.id.in_(items))
        guard = (a.c.owner == u.id) & a.c.id.in_(boxes)
        db.execute(a.update().where(guard).values(local_folders=a.c.local_folders))
        rows = db.execute(
            select(m.c.id, m.c.folder, m.c.local_revision, a.c.local_folders)
            .select_from(m.join(a))
            .where(a.c.owner == u.id, m.c.id.in_(items))
        ).all()
        if len(rows) != len(items):
            raise HTTPException(404, "Некоторые письма недоступны.")
        for row in rows:
            item = items[row.id]
            if row.local_revision != item.revision:
                raise conflict()
            values = {}
            if "folder" in item.model_fields_set:
                dest = item.folder
                if (
                    dest is not None
                    and dest not in ("ARCHIVE", "TRASH", "INBOX")
                    and dest not in (row.local_folders or {})
                ):
                    raise conflict()
                if dest not in (None, "TRASH") and row.folder not in ("INBOX", "ARCHIVE"):
                    raise HTTPException(
                        422, "В эту папку можно переместить только входящие и архивные письма."
                    )
                values["local_folder"] = None if dest == row.folder else dest
            if "unread" in item.model_fields_set:
                values["local_unread"] = int(item.unread) if item.unread is not None else None
            if not values:
                raise HTTPException(422, "Выберите действие.")
            if not db.execute(
                m.update()
                .where(m.c.id == item.id, m.c.local_revision == item.revision)
                .values(**values, local_revision=item.revision + 1)
            ).rowcount:
                raise conflict()
    return {"count": len(items)}
