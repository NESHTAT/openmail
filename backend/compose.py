"""Unsent letters. No SMTP connection or remote images."""

import base64
import re
import secrets
from email.message import EmailMessage
from email.policy import SMTP
from typing import Annotated, Literal

from bs4 import BeautifulSoup, NavigableString
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from .auth import now, user
from .db import accounts, engine, letters

router = APIRouter(prefix="/api/letters")
Header = Annotated[str, Field(max_length=500, pattern=r"^[^\x00-\x1f]*$")]


class Content(BaseModel, extra="forbid"):
    to: Header = ""
    cc: Header = ""
    bcc: Header = ""
    subject: Header = ""
    html: str = Field(max_length=40000, pattern=r"^[^\x00]*$")


class Attachment(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=200, pattern=r"^[^/\\\x00-\x1f]+$")
    image: Literal["", "png", "jpeg"] = ""
    data: str


class Draft(BaseModel, extra="forbid"):
    revision: int = Field(ge=0, lt=2**63 - 1)
    content: Content
    files: list[Attachment] | None = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def check_files(self):
        size = 0
        for item in self.files or []:
            raw = base64.b64decode(item.data, validate=True)
            size += len(raw)
            if size > 5 * 1024 * 1024:
                raise ValueError("Too large")
            if item.image and not raw.startswith(
                {"png": b"\x89PNG\r\n\x1a\n", "jpeg": b"\xff\xd8\xff"}[item.image]
            ):
                raise ValueError("Invalid image")
        return self


def clean(html):
    soup = BeautifulSoup(html, "html.parser")
    allowed = "p div br b i u strong em a ul ol li table tbody thead tr th td blockquote".split()
    tags = soup.find_all(True)
    if len(tags) > 2000:
        raise HTTPException(422, "Слишком много элементов форматирования.")
    for tag in tags:
        href = tag.get("href", "")
        tag.attrs = {}
        if tag.name not in allowed:
            tag.name = "span"
        elif tag.name == "a" and re.fullmatch(r"https?://[^\s\x00-\x1f]+", href, re.I):
            tag["href"] = href
        elif tag.name == "table":
            tag["border"] = "1"
    for node in soup.find_all(string=True):
        if type(node) is not NavigableString:
            node.extract()
    return soup


def scope(box, owner):
    return (letters.c.account == box) & letters.c.account.in_(
        select(accounts.c.id).where(accounts.c.owner == owner)
    )


@router.get("/{box}")
def listing(box: str, u=Depends(user)):
    with engine.connect() as db:
        rows = db.execute(
            select(
                letters.c.id,
                letters.c.content["subject"].as_string().label("subject"),
                letters.c.updated,
                letters.c.revision,
            )
            .where(scope(box, u.id))
            .order_by(letters.c.updated.desc())
        )
        return [dict(row) for row in rows.mappings()]


def load(box, uid, owner):
    with engine.connect() as db:
        row = (
            db.execute(select(letters).where(scope(box, owner), letters.c.id == uid))
            .mappings()
            .first()
        )
        if not row:
            raise HTTPException(404)
        return dict(row)


@router.get("/{box}/{uid}")
def read(box: str, uid: str, u=Depends(user)):
    return load(box, uid, u.id)


@router.post("/{box}/{uid}")
def save(box: str, uid: str, b: Draft, u=Depends(user)):
    values = dict(content=b.content.model_dump(), updated=now(), revision=b.revision + 1)
    if b.files is not None:
        values["files"] = [item.model_dump() for item in b.files]
    with engine.begin() as db:
        if uid == "new" and not b.revision:
            if not db.scalar(
                select(accounts.c.id)
                .where(accounts.c.owner == u.id, accounts.c.id == box)
                .with_for_update()
            ):
                raise HTTPException(404)
            uid = secrets.token_hex(16)
            values.setdefault("files", [])
            db.execute(letters.insert().values(id=uid, account=box, **values))
        elif not db.execute(
            letters.update()
            .where(scope(box, u.id), letters.c.id == uid, letters.c.revision == b.revision)
            .values(**values)
        ).rowcount:
            raise HTTPException(
                409, "Черновик изменён или удалён. Сохраните свою версию как копию."
            )
    return dict(id=uid, revision=b.revision + 1)


@router.post("/{box}/{uid}/delete")
def delete(box: str, uid: str, revision: int, u=Depends(user)):
    with engine.begin() as db:
        if not db.execute(
            letters.delete().where(
                scope(box, u.id), letters.c.id == uid, letters.c.revision == revision
            )
        ).rowcount:
            raise HTTPException(409, "Черновик изменён или удалён. Обновите список.")


@router.get("/{box}/{uid}/draft.eml")
def download(box: str, uid: str, revision: int, u=Depends(user)):
    row = load(box, uid, u.id)
    if row["revision"] != revision:
        raise HTTPException(409, "Черновик изменился. Откройте его заново.")
    body = row["content"]
    msg = EmailMessage(policy=SMTP)
    msg["X-Unsent"] = "1"
    msg["Subject"] = body["subject"]
    for key in ["To", "Cc", "Bcc"]:
        addresses = []
        for address in re.split("[,;]", body[key.lower()]):
            if address.strip():
                try:
                    addresses.append(
                        validate_email(
                            address.strip(), check_deliverability=False, allow_smtputf8=False
                        ).ascii_email
                    )
                except EmailNotValidError:
                    raise HTTPException(422, "Проверьте адреса получателей.") from None
        if addresses:
            msg[key] = ", ".join(addresses)
    soup = clean(body["html"])
    html = str(soup)
    for tag in soup.find_all(["br", "div", "p", "tr", "li", "td", "th", "a"]):
        if tag.name == "a":
            if tag.get("href") and tag.get_text() != tag["href"]:
                tag.insert_after(" <" + tag["href"] + ">")
        else:
            tag.insert_after("\t" if tag.name in ("td", "th") else "\n")
    msg.set_content(soup.get_text().strip() or " ")
    for i, item in enumerate(row["files"]):
        if item["image"]:
            html += f'<p><img src="cid:{uid}.{i}@openmail.invalid"></p>'
    msg.add_alternative(html, subtype="html")
    rich = msg.get_payload()[1]
    for i, item in enumerate(row["files"]):
        data = base64.b64decode(item["data"])
        if item["image"]:
            rich.add_related(
                data,
                maintype="image",
                subtype=item["image"],
                cid=f"<{uid}.{i}@openmail.invalid>",
                filename=item["name"],
                disposition="inline",
            )
        else:
            msg.add_attachment(
                data, maintype="application", subtype="octet-stream", filename=item["name"]
            )
    return Response(
        msg.as_bytes(),
        media_type="message/rfc822",
        headers={"Content-Disposition": 'attachment; filename="OpenMail.eml"'},
    )
