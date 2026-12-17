import secrets
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from .auth import now, user
from .db import accounts, documents, engine, memory, messages

router = APIRouter(prefix="/api/memory")


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str = Field(min_length=1, max_length=1000)
    kind: Literal["fact", "mine", "theirs"]
    due: date | None = None
    state: Literal["active", "done", "cancelled"] = "active"

    def values(self):
        if self.kind == "fact" and (self.due or self.state != "active"):
            raise HTTPException(422, "У факта нет срока или статуса выполнения")
        return self.model_dump(mode="json", include={"note", "kind", "due", "state"})


class Confirm(Note):
    quote: str = Field(min_length=1, max_length=1000)
    part: int | None = Field(default=None, ge=0, lt=100)
    confirmed: Literal[True]


class Update(Note):
    revision: int = Field(ge=1)


def entries(owner, account):
    return (
        select(memory, messages.c.subject, messages.c.files)
        .select_from(memory.join(messages).join(accounts))
        .where(accounts.c.owner == owner, messages.c.account == account)
        .order_by(memory.c.due.asc().nullslast(), memory.c.created.desc(), memory.c.id)
    )


@router.get("/{account}")
def list_notes(account: str, u=Depends(user)):
    with engine.connect() as db:
        if not db.scalar(
            select(accounts.c.id).where(accounts.c.owner == u.id, accounts.c.id == account)
        ):
            raise HTTPException(404)
        return [dict(row) for row in db.execute(entries(u.id, account)).mappings()]


@router.post("/confirm/{message}")
def save(message: str, b: Confirm, u=Depends(user)):
    with engine.begin() as db:
        row = db.execute(
            select(messages.c.body)
            .select_from(messages.join(accounts))
            .where(accounts.c.owner == u.id, messages.c.id == message)
            .with_for_update(of=messages)
        ).first()
        if not row:
            raise HTTPException(404)
        text = row.body
        if b.part is not None:
            text = db.scalar(
                select(documents.c.text)
                .where(documents.c.message == message, documents.c.part == b.part)
                .with_for_update()
            )
        if not text or b.quote not in text:
            raise HTTPException(422, "Цитата не найдена в источнике")
        id = secrets.token_hex(16)
        db.execute(
            memory.insert().values(
                id=id,
                message=message,
                part=b.part,
                quote=b.quote,
                revision=1,
                created=now(),
                **b.values(),
            )
        )
    return id


def change(db, id, owner, revision, values=None):
    guard = (memory.c.id == id) & memory.c.message.in_(
        select(messages.c.id).join(accounts).where(accounts.c.owner == owner)
    )
    stmt = (
        memory.delete()
        if values is None
        else memory.update().values(**values, revision=revision + 1)
    )
    if not db.execute(stmt.where(guard, memory.c.revision == revision)).rowcount:
        if db.scalar(select(memory.c.id).where(guard)):
            raise HTTPException(409, "Запись изменилась. Обновите страницу.")
        raise HTTPException(404)


@router.post("/edit/{id}")
def edit(id: str, b: Update, u=Depends(user)):
    with engine.begin() as db:
        change(db, id, u.id, b.revision, b.values())


@router.post("/delete/{id}")
def remove(id: str, revision: int, u=Depends(user)):
    with engine.begin() as db:
        change(db, id, u.id, revision)
