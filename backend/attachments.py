import hashlib
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from . import sandbox
from .auth import throttle, upsert, user
from .db import accounts as a
from .db import documents as d
from .db import engine
from .db import messages as m
from .documents import FORMATS, MAX_TEXT
from .mail_oauth import mailbox
from .preview import preview

router = APIRouter(prefix="/api/documents")
DEMO_NAME = "План экранов.csv"
DEMO_SCAN = "Скан заказа.jpg"
DEMO_DATA = "Экран;Версия;Статус\nНавигация;02;Готово\nКаталог;03;На проверке".encode()


def owned(db, owner, message, lock=False):
    stmt = (
        select(
            a.c.id,
            m.c.uid,
            m.c.epoch,
            m.c.folder,
            m.c.files,
            m.c.mime_sha256,
            m.c.ews_id,
            a.c.protocol,
            a.c.smtp_sender,
            a.c.host,
            a.c.login,
            a.c.secret,
            a.c.oauth,
        )
        .select_from(m.join(a))
        .where(m.c.id == message, a.c.owner == owner)
    )
    row = db.execute(stmt.with_for_update() if lock else stmt).first()
    if not row:
        raise HTTPException(404)
    return row


@router.get("/{message}")
def list_documents(message: str, u=Depends(user)):
    with engine.connect() as db:
        owned(db, u.id, message)
        return [dict(row) for row in db.execute(select(d).where(d.c.message == message)).mappings()]


@router.post("/{message}/{part}/remove")
def forget(message: str, part: int, u=Depends(user)):
    with engine.begin() as db:
        owned(db, u.id, message, True)
        db.execute(d.delete().where(d.c.message == message, d.c.part == part))


def load(message, part, request, u, *, index):
    with engine.connect() as db:
        row = owned(db, u.id, message)
        if not 0 <= part < len(row.files):
            raise HTTPException(404)
        filename = row.files[part]
        kind = filename.rsplit(".", 1)[-1].lower()
        if kind not in FORMATS or not re.fullmatch(r"[^/\\:\x00-\x1f]+[.][a-zA-Z]+", filename):
            raise HTTPException(415, "Формат или имя файла не поддерживаются")
        if index and db.scalar(select(d.c.message).where(d.c.message == message, d.c.part == part)):
            return
    throttle(
        request, u.email, "document" if index or kind in ("docx", "xlsx", "pdf") else "preview"
    )
    if row.host:
        try:
            data = mailbox(row).attachment(
                row.epoch, row.uid, part, filename, row.folder, row.mime_sha256
            )
        except Exception:
            raise HTTPException(409, "Обновите почту и проверьте доступ к источнику") from None
    elif filename == DEMO_NAME:
        data = DEMO_DATA
    elif filename == DEMO_SCAN:
        data = Path(__file__).with_name("demo-scan.jpg").read_bytes()
    else:
        raise HTTPException(404)
    return kind, data


@router.post("/{message}/{part}/preview")
def view_document(message: str, part: int, request: Request, u=Depends(user)):
    kind, data = load(message, part, request, u, index=False)
    try:
        return preview(kind, data)
    except OSError:
        raise HTTPException(503, "Для этого формата нужен серверный обработчик OpenMail.") from None
    except ValueError:
        raise HTTPException(
            422,
            "Не удалось показать файл. Проверьте формат и размер: до 1 МБ, изображения до 12 Мп.",
        ) from None


def desktop_text(kind, data):
    """Index only the same bounded plain text shown by desktop preview."""
    if kind not in ("txt", "csv"):
        raise ValueError()
    view = preview(kind, data)
    text = view["text"] if kind == "txt" else "\n".join("\t".join(row) for row in view["rows"])
    if not text.strip():
        raise ValueError()
    if view.get("truncated") or len(text) > MAX_TEXT:
        marker = "\n[сокращено]"
        text = text[: MAX_TEXT - len(marker)] + marker
    return text


@router.post("/{message}/{part}")
def read_document(message: str, part: int, request: Request, u=Depends(user)):
    source = load(message, part, request, u, index=True)
    if source is None:
        return
    kind, data = source
    local = getattr(request.app.state, "desktop", False) and kind in ("txt", "csv")
    try:
        text = desktop_text(kind, data) if local else sandbox.request(kind, data)
    except OSError:
        raise HTTPException(503, "Изолированный обработчик недоступен") from None
    except ValueError:
        if local:
            raise HTTPException(
                422, "Проверьте кодировку UTF-8 и размер до 1 МБ. Для CSV — не более 30 столбцов."
            ) from None
        raise HTTPException(
            422, "Не удалось прочитать файл или распознать текст. Лимит 1 МБ, изображения до 12 Мп."
        ) from None
    with engine.begin() as db:
        owned(db, u.id, message, True)
        db.execute(
            upsert(d)
            .values(
                message=message,
                part=part,
                sha256=hashlib.sha256(data).hexdigest(),
                text=text,
                version="desktop-text-1" if local else "extract-2",
            )
            .on_conflict_do_nothing()
        )
