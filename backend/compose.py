"""Versioned drafts, EML export and confirmed submission."""

import base64
import hashlib
import json
import re
import secrets
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.policy import SMTP
from html import escape
from pathlib import Path
from typing import Annotated, Literal

from bs4 import BeautifulSoup, NavigableString
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StrictBool, model_validator
from sqlalchemy import case, select

from .attachments import DEMO_DATA, DEMO_NAME, DEMO_SCAN, owned
from .auth import now, throttle, user
from .db import accounts, engine, letters, messages
from .delivery import envelope, server, submit
from .mail_oauth import mailbox

router = APIRouter(prefix="/api/letters")
Header = Annotated[str, Field(max_length=500, pattern=r"^[^\x00-\x1f]*$")]
MESSAGE_ID = r"^<[a-zA-Z0-9._%+=~-]+@[a-zA-Z0-9.-]+>$"
MessageID = Annotated[str, Field(max_length=500, pattern=MESSAGE_ID)]


class Content(BaseModel, extra="forbid"):
    references: list[MessageID] = Field(default_factory=list, max_length=20)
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


def reply_addresses(msg, login, sent, all_recipients):
    seen = {login.strip().casefold()}

    def collect(*headers):
        result = []
        for key in headers:
            for field in msg.get_all(key, []):
                if field.defects:
                    raise ValueError()
                for item in field.addresses:
                    address = validate_email(
                        item.addr_spec, check_deliverability=False, allow_smtputf8=False
                    ).ascii_email
                    if address.casefold() not in seen:
                        result.append(address)
                        seen.add(address.casefold())
        return ", ".join(result)

    to = collect("To" if sent else "Reply-To" if "Reply-To" in msg else "From")
    cc = collect("To", "Cc") if all_recipients else ""
    return (to, cc) if to else (cc, "")


def original(row, digest):
    if not digest:
        raise ValueError()
    source = mailbox(row)
    if row.protocol == "ews":
        raw = source.raw(row.ews_id)
    else:
        with source.inbox(row.folder) as (client, epoch):
            if epoch != row.epoch:
                raise ValueError()
            raw = source.fetch(client, row.uid)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError()
    return BytesParser(policy=policy.default).parsebytes(raw)


def forwarded_files(msg, names):
    if msg is None:
        demo = {
            DEMO_NAME: DEMO_DATA,
            DEMO_SCAN: Path(__file__).with_name("demo-scan.jpg").read_bytes(),
        }
        return [(name, demo[name]) for name in names]
    parts = [p for p in msg.walk() if p.get_filename() or p.is_attachment()]
    if [p.get_filename() for p in parts] != names:
        raise ValueError()
    files = []
    for part in parts:
        data = part.get_payload(decode=True)
        if data is None or part.defects:
            raise ValueError()
        files.append((part.get_filename(), data))
    return files


def quote_text(text):
    return escape(text).replace("\n", "<br>")


def quote_body(msg, body):
    part = msg.get_body(preferencelist=("html", "plain")) if msg else None
    if part is None:
        return quote_text(body)
    if part.get_content_type() == "text/plain":
        return quote_text(part.get_content())
    soup = BeautifulSoup(part.get_content(), "html.parser")
    for tag in soup.select("head, style, script, template, [hidden], img, svg, iframe, object"):
        tag.decompose()
    return str(clean(str(soup.body or soup))) if soup.get_text(strip=True) else quote_text(body)


def reply_chain(msg):
    parent = str(msg.get("Message-ID", "")).strip()
    if len(parent) > 500 or not re.fullmatch(MESSAGE_ID, parent):
        return []
    previous = str(msg.get("References") or msg.get("In-Reply-To") or "")
    ids = [
        s for s in previous.split() if len(s) <= 500 and re.fullmatch(MESSAGE_ID, s) and s != parent
    ]
    return [*ids[:1], *ids[1:][-18:], parent]


@router.post("/{box}/prepare/{message}")
def prepare(
    box: str,
    message: str,
    mode: Literal["reply", "all", "forward"],
    request: Request,
    text_only: bool = False,
    u=Depends(user),
):
    with engine.connect() as db:
        row = owned(db, u.id, message)
        if row.id != box:
            raise HTTPException(404)
        source = db.execute(
            select(messages).where(messages.c.id == message, messages.c.account == box)
        ).first()
        if not source:
            raise HTTPException(404)
    forward = mode == "forward"
    prefix = "Fwd" if forward else "Re"
    subject = re.sub(r"[\x00-\x1f]", " ", source.subject or "")
    if not re.match(rf"^{prefix}\s*:", subject, re.I):
        subject = f"{prefix}: {subject}"[:500]
    if row.host and not text_only:
        throttle(request, u.email, "prepare")
    try:
        msg = original(row, source.mime_sha256) if row.host and not text_only else None
        to = cc = ""
        files = []
        if not text_only:
            if forward:
                files = forwarded_files(msg, row.files)
            elif msg is not None:
                to, cc = reply_addresses(
                    msg, row.smtp_sender or row.login, row.folder == "SENT", mode == "all"
                )
            else:
                to = {
                    "Анна Мирова": "anna@example.org",
                    "Илья Левин": "ilya@example.org",
                    "Нина Белова": "nina@example.org",
                }.get(source.recipients if row.folder == "SENT" else source.sender, "")
        heading = f"От: {source.sender}"
        if forward:
            heading += f"\nКому: {source.recipients}\nТема: {source.subject}"
        body = quote_body(msg, source.body or "")
        intro = f"<p><br></p><blockquote><p>{quote_text(heading)}</p>"
        if text_only and len(intro) + len(body) > 38000:
            body = quote_text((source.body or "")[:4500]) + "<p>… [цитата сокращена]</p>"
        return Draft(
            revision=0,
            content=Content(
                to=to,
                cc=cc,
                subject=subject,
                html=f"{intro}{body}</blockquote>",
                references=reply_chain(msg) if msg is not None and not forward else [],
            ),
            files=[
                Attachment(name=name, data=base64.b64encode(data).decode()) for name, data in files
            ],
        )
    except Exception:
        raise HTTPException(
            409,
            "Не удалось перенести оригинал целиком. Проверьте доступ к почте и ограничения редактора.",
        ) from None


def interrupted():
    # A terminated process cannot finalize its claim. Never resubmit it.
    return (letters.c.delivery == "sending") & (letters.c.updated < now() - 1800)


@router.get("/{box}")
def listing(box: str, u=Depends(user)):
    with engine.connect() as db:
        rows = db.execute(
            select(
                letters.c.id,
                letters.c.content["subject"].as_string().label("subject"),
                letters.c.recovered_subject.is_not(None).label("recovered"),
                letters.c.updated,
                letters.c.scheduled_at,
                letters.c.revision,
                case((interrupted(), "unknown"), else_=letters.c.delivery).label("delivery"),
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
    row = load(box, uid, u.id)
    row.pop("scheduled_route", None)
    if row["delivery"] == "sending" and row["updated"] < now() - 1800:
        row["delivery"] = "unknown"
    return row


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
            .where(
                scope(box, u.id),
                letters.c.id == uid,
                letters.c.revision == b.revision,
                letters.c.delivery.is_(None) | (letters.c.delivery == "failed"),
            )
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
                scope(box, u.id),
                letters.c.id == uid,
                letters.c.revision == revision,
                letters.c.delivery.is_distinct_from("scheduled"),
                letters.c.delivery.is_distinct_from("sending") | interrupted(),
            )
        ).rowcount:
            raise HTTPException(409, "Черновик изменён или удалён. Обновите список.")


def render(row):
    uid = row["id"]
    body = row["content"]
    msg = EmailMessage(policy=SMTP)
    msg["X-Unsent"] = "1"
    msg["Subject"] = body["subject"]
    if refs := body.get("references"):
        msg["In-Reply-To"] = refs[-1]
        msg["References"] = " ".join(refs)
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
    msg.set_content(soup.get_text().strip() or " ", cte="base64")
    for i, item in enumerate(row["files"]):
        if item["image"]:
            html += f'<p><img src="cid:{uid}.{i}@openmail.invalid"></p>'
    msg.add_alternative(html, subtype="html", cte="base64")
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
    return msg


@router.get("/{box}/{uid}/draft.eml")
def download(box: str, uid: str, revision: int, u=Depends(user)):
    row = load(box, uid, u.id)
    if row["revision"] != revision:
        raise HTTPException(409, "Черновик изменился. Откройте его заново.")
    msg = render(row)
    return Response(
        msg.as_bytes(),
        media_type="message/rfc822",
        headers={"Content-Disposition": 'attachment; filename="OpenMail.eml"'},
    )


class Confirmation(BaseModel, extra="forbid"):
    revision: int = Field(ge=1, lt=2**63 - 1, strict=True)
    confirmed: StrictBool
    smtp: str
    scheduled_at: int | None = Field(default=None, ge=1, lt=2**53, strict=True)
    grace: StrictBool = False


def route_key(account):
    # Bind the job to this exact SMTP configuration, including encrypted credentials.
    config = [
        server(account),
        account.smtp_login or account.login,
        account.smtp_secret or account.secret,
    ]
    return hashlib.sha256(json.dumps(config).encode()).hexdigest()


class Cancel(BaseModel, extra="forbid"):
    revision: int = Field(ge=1, lt=2**63 - 1, strict=True)


@router.post("/{box}/{uid}/cancel")
def cancel(box: str, uid: str, b: Cancel, u=Depends(user)):
    with engine.begin() as db:
        if not db.execute(
            letters.update()
            .where(
                scope(box, u.id),
                letters.c.id == uid,
                letters.c.revision == b.revision,
                letters.c.delivery == "scheduled",
            )
            .values(
                delivery=None,
                scheduled_at=None,
                scheduled_route=None,
                updated=now(),
                revision=b.revision + 1,
            )
        ).rowcount:
            raise HTTPException(409, "Отменить не удалось. Проверьте статус в «Исходящих».")
    return {"revision": b.revision + 1}


@router.post("/{box}/{uid}/send")
def send(box: str, uid: str, b: Confirmation, request: Request, u=Depends(user)):
    if not b.confirmed:
        raise HTTPException(400, "Подтвердите отправку.")
    row = load(box, uid, u.id)
    if row["revision"] != b.revision or row["delivery"] not in (None, "failed"):
        raise HTTPException(409, "Проверьте текущую версию в черновиках или исходящих.")
    with engine.connect() as db:
        account = db.execute(
            select(accounts).where(accounts.c.id == box, accounts.c.owner == u.id)
        ).first()
    if not account or not (host := server(account)) or host != b.smtp:
        raise HTTPException(403, "Отправка недоступна для этого ящика.")
    args = envelope(
        render(row), "demo@example.org" if host == "demo" else account.smtp_sender or account.login
    )
    stamp = now()
    due = b.scheduled_at
    if b.grace:
        if due is not None:
            raise HTTPException(422, "Выберите один режим отправки.")
        due = stamp + 15
    if due is not None and not stamp + 15 <= due <= stamp + 365 * 86400:
        raise HTTPException(422, "Выберите время от 15 секунд до года вперёд.")
    throttle(request, u.email, "submit")
    # Commit the claim before opening a socket. Even a crash must not replay DATA.
    version = b.revision + 1
    with engine.begin() as db:
        if not db.execute(
            letters.update()
            .where(
                scope(box, u.id),
                letters.c.id == uid,
                letters.c.revision == b.revision,
                letters.c.delivery.is_(None) | (letters.c.delivery == "failed"),
            )
            .values(
                delivery="scheduled" if due else "sending",
                revision=version,
                updated=stamp,
                scheduled_at=due,
                scheduled_route=route_key(account) if due else None,
            )
        ).rowcount:
            raise HTTPException(409, "Письмо уже обрабатывается или изменилось.")
    if due:
        return {"delivery": "scheduled", "scheduled_at": due}
    return complete(uid, version, submit(host, account, *args))


def complete(uid, version, status):
    with engine.begin() as db:
        db.execute(
            letters.update()
            .where(
                letters.c.id == uid,
                letters.c.revision == version,
                letters.c.delivery == "sending",
            )
            .values(delivery=status, updated=now())
        )
    return {"delivery": status}


def dispatch_due():
    """Claim one job atomically. A committed claim is never retried, even after a crash."""
    stamp = now()
    with engine.begin() as db:
        row = (
            db.execute(
                select(letters)
                .where(letters.c.delivery == "scheduled", letters.c.scheduled_at <= stamp)
                .order_by(letters.c.scheduled_at, letters.c.id)
                .limit(1)
            )
            .mappings()
            .first()
        )
        if row is None:
            return False
        account = db.execute(
            select(accounts).where(accounts.c.id == row["account"]).with_for_update()
        ).first()
        if account is None:
            return False
        version = row["revision"] + 1
        host = server(account)
        valid = (
            host
            and route_key(account) == row["scheduled_route"]
            and stamp - row["scheduled_at"] <= 900
        )
        if not db.execute(
            letters.update()
            .where(
                letters.c.id == row["id"],
                letters.c.revision == row["revision"],
                letters.c.delivery == "scheduled",
            )
            .values(
                delivery="sending" if valid else "failed",
                revision=version,
                updated=stamp,
                scheduled_at=None,
                scheduled_route=None,
            )
        ).rowcount:
            return False
    if valid:
        try:
            args = envelope(
                render(row),
                "demo@example.org" if host == "demo" else account.smtp_sender or account.login,
            )
        except Exception:
            status = "failed"
        else:
            status = submit(host, account, *args)
        complete(row["id"], version, status)
    return True
