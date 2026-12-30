import errno
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field, StrictBool
from pydantic_core import to_json
from sqlalchemy import func, select
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import backup
from .agent import chat, contact_report, mailbox_report, project_name, project_report
from .attachments import DEMO_NAME, DEMO_SCAN
from .attachments import router as attachment_router
from .auth import cipher, now, router, throttle, user, verify
from .auth import key as profile_key
from .calendar import calendar_rows
from .calendar import router as calendar_router
from .comparison import comparison_report
from .compose import router as compose_router
from .connector import (
    PROVIDERS,
    AuthorizationExpired,
    Imap,
    custom_host,
    desktop_custom_imap,
    hosts,
    permitted,
    suggested_host,
)
from .db import accounts as a
from .db import (
    documents,
    engine,
    events,
    letters,
    memory,
    projects,
    schema,
    users,
    visible_folder,
    visible_unread,
)
from .db import messages as m
from .delivery import custom_login, server
from .ews import Exchange as EWS
from .followups import annotate_batches
from .intelligence import categories, converse, infer, is_local
from .mail_oauth import options as oauth_options
from .mail_oauth import router as oauth_router
from .memory import entries
from .memory import router as memory_router
from .models import active, credential
from .models import router as models_router
from .organize import router as organize_router
from .rules import Rules, apply_rules
from .sandbox import SOCKET
from .search import Filters, InvalidSearchAmount, InvalidSearchDate, parse, project_matches, search
from .worker import record

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router)
app.include_router(attachment_router)
app.include_router(memory_router)
app.include_router(calendar_router)
app.include_router(compose_router)
app.include_router(organize_router)
app.include_router(models_router)
app.include_router(oauth_router)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=os.getenv("OPENMAIL_HOSTS", "127.0.0.1,localhost").split(","),
)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Проверьте поля формы"}, 422)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method != "GET" and (
        request.headers.get("x-openmail") != "1"
        or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
    ):
        return JSONResponse({}, 403)
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        limit = 7300000 if request.url.path.startswith("/api/letters/") else 100000
        if not length.isdecimal() or len(length) > 7 or int(length) > limit:
            return JSONResponse({"detail": "Слишком большой запрос"}, 413)
    try:
        response = await call_next(request)
    except Exception as exc:
        print('{"event":"request_failed","type":"' + type(exc).__name__ + '"}', flush=True)
        return JSONResponse({"detail": "Ошибка сервера"}, 500)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/api/health")
def health():
    with engine.connect() as c:
        c.execute(select(a.c.id).limit(0))
    return {"ok": True}


@app.get("/api/me")
def me(u=Depends(user)):
    with engine.connect() as c:
        rows = c.execute(
            select(
                a.c.id,
                a.c.host,
                a.c.login,
                a.c.state,
                a.c.days,
                a.c.last_sync,
                a.c.oauth,
                a.c.protocol,
                a.c.smtp_host,
                a.c.smtp_port,
                a.c.smtp_sender,
                a.c.smtp_login,
                a.c.folders,
                a.c.local_folders,
                a.c.inbox_cursor["sequence"].as_integer().label("arrival"),
                select(func.min(memory.c.due))
                .select_from(memory.join(m))
                .where(m.c.account == a.c.id, memory.c.state == "active")
                .scalar_subquery()
                .label("next_due"),
                select(func.min(events.c.day))
                .select_from(events.join(m))
                .where(m.c.account == a.c.id, events.c.state == "active")
                .scalar_subquery()
                .label("next_event"),
                select(func.count())
                .select_from(m)
                .where(m.c.account == a.c.id, visible_folder == "INBOX", visible_unread == 1)
                .scalar_subquery()
                .label("unread"),
            )
            .where(a.c.owner == u.id)
            .order_by(a.c.id)
        )
        return dict(
            email=u.email,
            desktop=getattr(app.state, "desktop", False),
            accounts=[dict(r, smtp=server(r)) for r in rows.mappings()],
            hosts=hosts(),
            custom_imap=desktop_custom_imap(),
            document_parser=Path(SOCKET).is_socket(),
            ews_enabled=desktop_custom_imap() or bool(os.getenv("EWS_HOSTS")),
            smtp_enabled=desktop_custom_imap() or bool(os.getenv("SMTP_HOSTS")),
            providers=PROVIDERS,
            oauth=oauth_options(),
            ai=active(c, u.id),
            categories=categories,
        )


class Account(BaseModel):
    host: str = ""
    exchange: bool = False
    protocol: Literal["imap", "ews"] = "imap"
    login: str = Field(default="", max_length=254, pattern=r"^[^\x00-\x1f]*$")
    password: str = Field(default="", max_length=512, pattern=r"^[^\x00-\x1f]*$")
    days: Literal[7, 30, 90] = 7
    demo: bool = False


@app.post("/api/accounts")
def add(b: Account, request: Request, u=Depends(user)):
    throttle(request, u.email, "connect")
    if b.demo:
        b = Account(demo=True, login="Демонстрация")
    else:
        b.login = b.login.strip()
        b.host = b.host.strip().lower()
        suggested = suggested_host(b.login)
        if suggested and b.host and b.host != suggested:
            raise HTTPException(400, "Сервер IMAP не соответствует адресу почты")
        b.host = b.host or suggested or ""
        if b.host == "outlook.office365.com":
            raise HTTPException(400, "Используйте вход через Microsoft")
        if not b.login or not b.password:
            raise HTTPException(400, "Введите логин и пароль")
        if b.protocol == "ews":
            if not permitted(b.host, "EWS"):
                raise HTTPException(
                    400,
                    "Укажите разрешённое имя сервера Exchange. Для сервера OpenMail проверьте EWS_HOSTS.",
                )
            try:
                EWS(b.host, b.login, b.password).find("INBOX", 1)
            except AuthorizationExpired:
                raise HTTPException(
                    400, "Exchange отклонил вход. Проверьте логин и поддержку Basic через HTTPS."
                ) from None
            except Exception:
                raise HTTPException(
                    400,
                    "Не удалось открыть EWS. Проверьте публичное имя, сертификат и доступ к /EWS/Exchange.asmx.",
                ) from None
        elif b.exchange:
            if not custom_host(b.host):
                raise HTTPException(
                    400, "Укажите DNS-имя своего сервера Exchange без https://, порта и пути."
                )
            if not desktop_custom_imap() and b.host not in hosts():
                raise HTTPException(400, "Сервер Exchange не разрешён в IMAP_HOSTS.")
            try:
                with Imap(b.host, b.login, b.password).inbox():
                    pass
            except AuthorizationExpired:
                raise HTTPException(
                    400, "Exchange отклонил вход. Проверьте логин, пароль и разрешение IMAP LOGIN."
                ) from None
            except Exception:
                raise HTTPException(
                    400,
                    "Не удалось открыть входящие. Проверьте публичное имя сервера, IMAP, TLS-сертификат и порт 993.",
                ) from None
        elif b.host not in hosts():
            raise HTTPException(400, "Проверьте параметры IMAP и список разрешённых серверов")
    id = secrets.token_hex(16)
    with engine.begin() as c:
        if c.scalar(
            select(a.c.id).where(a.c.owner == u.id, a.c.host == b.host, a.c.login == b.login)
        ):
            raise HTTPException(409, "Уже подключено")
        c.execute(
            a.insert().values(
                id=id,
                owner=u.id,
                login=b.login,
                host=b.host,
                protocol=b.protocol,
                secret=cipher.encrypt(b.password.encode()).decode(),
                days=b.days,
                state="Демо" if b.demo else "В очереди",
                due=now(),
                errors=0,
            )
        )
        if b.demo:
            for i, (sender, subject, body) in enumerate(
                [
                    (
                        "Анна Мирова",
                        "Макеты для проекта «Орбита»",
                        "Обновила первый экран и навигацию. Проверьте макеты до пятницы. Пришлите комментарии к навигации. Какой вариант оставим?",
                    ),
                    (
                        "Илья Левин",
                        "Счёт за печать",
                        "Важно: типография обновила счёт. Пришлите реквизиты для оплаты.",
                    ),
                    (
                        "Нина Белова",
                        "Встреча команды",
                        "Перенесли встречу на четверг. Повестка остаётся прежней.",
                    ),
                ]
            ):
                c.execute(
                    m.insert().values(
                        **record(
                            id,
                            "1",
                            i + 1,
                            i < 2,
                            dict(
                                sender=sender,
                                subject=subject,
                                body=body,
                                recipients="demo@example.org",
                                received=now() - 60 - i * 3700,
                                thread=str(i),
                                files=[DEMO_NAME, DEMO_SCAN] if i == 0 else [],
                            ),
                        )
                    )
                )
    return id


def account(c, id, u):
    row = c.execute(select(a).where(a.c.id == id, a.c.owner == u.id)).first()
    if not row:
        raise HTTPException(404)
    return row


Tone = Literal["Деловой", "Дружелюбный", "Кратко", "Официальный"]


class ContactStyle(BaseModel, extra="forbid", str_strip_whitespace=True):
    contact: str = Field(min_length=1, max_length=254, pattern=r"^[^\x00-\x1f]+$")
    tone: Tone


class Preferences(BaseModel, extra="forbid"):
    revision: int = Field(ge=0, lt=2**63 - 1, strict=True)
    tone: Tone
    by_name: StrictBool
    contacts: list[ContactStyle] = Field(max_length=100)


@app.get("/api/pixel/{box}")
def preferences(box: str, u=Depends(user)):
    with engine.connect() as c:
        row = account(c, box, u)
        return dict(
            revision=row.pixel_revision,
            **(row.pixel or dict(tone="Деловой", by_name=True, contacts=[])),
        )


@app.post("/api/pixel/{box}")
def set_preferences(box: str, b: Preferences, u=Depends(user)):
    with engine.begin() as c:
        row = account(c, box, u)
        seen = set()
        for item in b.contacts:
            item.contact = item.contact.casefold()
            if item.contact in seen:
                raise HTTPException(422, "Контакт повторяется.")
            if row.host or "@" in item.contact:
                if not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+", item.contact):
                    raise HTTPException(422, "Для контакта нужен один адрес почты.")
            seen.add(item.contact)
        data = b.model_dump(exclude={"revision"})
        if not c.execute(
            a.update()
            .where(a.c.id == box, a.c.owner == u.id, a.c.pixel_revision == b.revision)
            .values(pixel=data, pixel_revision=b.revision + 1)
        ).rowcount:
            raise HTTPException(409, "Настройки уже изменились. Обновите страницу.")
        return dict(revision=b.revision + 1, **data)


class Template(BaseModel, extra="forbid", str_strip_whitespace=True):
    name: str = Field(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f]+$")
    text: str = Field(min_length=1, max_length=1000, pattern=r"^[^\x00]+$")


class Library(BaseModel, extra="forbid", str_strip_whitespace=True):
    revision: int = Field(ge=0, lt=2**63 - 1)
    signature: str = Field(max_length=1000, pattern=r"^[^\x00]*$")
    templates: list[Template] = Field(max_length=20)


@app.get("/api/replies/{box}")
def replies(box: str, u=Depends(user)):
    with engine.connect() as c:
        row = account(c, box, u)
        return dict(
            revision=row.replies_revision, **(row.replies or dict(signature="", templates=[]))
        )


@app.post("/api/replies/{box}")
def save_replies(box: str, b: Library, u=Depends(user)):
    if len({t.name.casefold() for t in b.templates}) != len(b.templates):
        raise HTTPException(422, "У шаблонов должны быть разные названия.")
    data = b.model_dump(exclude={"revision"})
    with engine.begin() as c:
        account(c, box, u)
        result = c.execute(
            a.update()
            .where(a.c.id == box, a.c.owner == u.id, a.c.replies_revision == b.revision)
            .values(replies=data, replies_revision=b.revision + 1)
        )
        if not result.rowcount:
            raise HTTPException(
                409,
                "Библиотека изменилась в другой вкладке. Скопируйте правки и откройте её заново.",
            )
        return dict(revision=b.revision + 1, **data)


@app.get("/api/rules/{box}")
def list_rules(box: str, u=Depends(user)):
    with engine.connect() as c:
        row = account(c, box, u)
        return dict(revision=row.rules_revision, rules=row.rules or [])


@app.post("/api/rules/{box}")
def update_rules(box: str, b: Rules, preview: bool = False, u=Depends(user)):
    with engine.begin() as c:
        row = account(c, box, u)
        rules = b.model_dump()["rules"]
        conflict = HTTPException(409, "Правила уже изменены. Загрузите актуальную версию.")
        if row.rules_revision != b.revision:
            raise conflict
        if preview:
            stmt = (
                select(
                    m.c.id,
                    visible_folder.label("folder"),
                    m.c.category,
                    m.c.analysis,
                    m.c.sender,
                    m.c.subject,
                    m.c.body,
                    m.c.files,
                )
                .where(m.c.account == box, visible_folder.in_(["INBOX", "ARCHIVE"]))
                .order_by(m.c.received.desc(), m.c.id)
            )
            samples = []
            counts = [0] * len(rules)
            for batch in c.execute(stmt).mappings().partitions(100):
                rows = [dict(r) for r in batch]
                apply_rules(rows, rules)
                for item in rows:
                    if "rule_position" in item:
                        index = item["rule_position"] - 1
                        counts[index] += 1
                        if counts[index] <= 3:
                            samples.append(
                                dict(index=index, subject=item["subject"], sender=item["sender"])
                            )
            return dict(counts=counts, samples=samples)
        result = c.execute(
            a.update()
            .where(a.c.id == box, a.c.owner == u.id, a.c.rules_revision == b.revision)
            .values(rules=rules, rules_revision=b.revision + 1)
        )
        if not result.rowcount:
            raise conflict
        return dict(revision=b.revision + 1, rules=rules)


class Project(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    terms: list[str] = Field(min_length=1, max_length=20)

    def values(self):
        terms = list(dict.fromkeys(t.strip().lower() for t in self.terms))
        if (
            not self.name.strip()
            or any(not 2 <= len(t) <= 120 for t in terms)
            or "\0" in self.name + "".join(terms)
        ):
            raise HTTPException(422, "Укажите название и фразы от 2 до 120 символов")
        return dict(name=self.name.strip(), terms=terms)


def project_list(c, box):
    rows = c.execute(
        select(projects).where(projects.c.account == box).order_by(projects.c.name, projects.c.id)
    )
    return [dict(row) for row in rows.mappings()]


@app.get("/api/projects/{box}")
def list_projects(box: str, u=Depends(user)):
    with engine.connect() as c:
        account(c, box, u)
        return project_list(c, box)


@app.post("/api/projects/{box}")
def add_project(box: str, b: Project, u=Depends(user)):
    with engine.begin() as c:
        if not c.scalar(select(a.c.id).where(a.c.id == box, a.c.owner == u.id).with_for_update()):
            raise HTTPException(404)
        if (
            c.scalar(select(func.count()).select_from(projects).where(projects.c.account == box))
            >= 50
        ):
            raise HTTPException(409, "В ящике уже 50 проектов")
        uid = secrets.token_hex(16)
        c.execute(projects.insert().values(id=uid, account=box, revision=1, **b.values()))
        return uid


@app.post("/api/projects/{box}/{uid}")
def change_project(
    box: str,
    uid: str,
    revision: int,
    b: Project | None = None,
    delete: bool = False,
    u=Depends(user),
):
    if delete != (b is None):
        raise HTTPException(422)
    with engine.begin() as c:
        account(c, box, u)
        stmt = (
            projects.delete()
            if delete
            else projects.update().values(revision=projects.c.revision + 1, **b.values())
        )
        result = c.execute(
            stmt.where(
                projects.c.id == uid, projects.c.account == box, projects.c.revision == revision
            )
        )
        if not result.rowcount:
            raise HTTPException(409, "Проект изменён или удалён. Обновите список.")


class Exchange(BaseModel):
    question: str = Field(max_length=2000)
    reply: str = Field(max_length=4000)


class ChatModel(BaseModel):
    connection: str = "server"
    base: str
    model: str
    consent: Literal[True]
    approvedMail: str | None = Field(default=None, max_length=64)
    history: list[Exchange] = Field(default_factory=list, max_length=4)


class Question(BaseModel):
    filters: Filters | None = None
    contacts: list[str] | None = Field(default=None, min_length=1, max_length=20)
    project: str | None = Field(default=None, max_length=64)
    timezone_minutes: int = Field(default=0, ge=-720, le=840)
    offset: int = Field(default=0, ge=0, le=1000000)
    question: str = Field(min_length=1, max_length=2000)
    current: str | None = None
    previous: list[str] = Field(default_factory=list, max_length=10)
    ai: ChatModel | None = None


@app.post("/api/agent/{id}")
def agent(id: str, b: Question, request: Request, u=Depends(user)):
    with engine.connect() as c:
        account(c, id, u)
        if b.contacts is not None:
            if b.project is not None or any(not 1 <= len(v) <= 1500 for v in b.contacts):
                raise HTTPException(422)
            return contact_report(c, u.id, id, b.contacts, b.offset, b.timezone_minutes) | {
                "localReport": True
            }
        if b.project is not None:
            project = c.execute(
                select(projects).where(projects.c.account == id, projects.c.id == b.project)
            ).first()
            if not project:
                raise HTTPException(404, "Проект не найден в этом ящике")
            return project_report(c, u.id, id, project, b.offset, b.timezone_minutes) | {
                "localReport": True
            }
        if b.filters is not None:
            return search(c, u.id, id, b.filters, b.offset, b.timezone_minutes)
        comparison = comparison_report(c, u.id, id, b.question, b.timezone_minutes)
        if comparison is not None:
            return comparison
        today = datetime.now(timezone(timedelta(minutes=b.timezone_minutes))).date()
        try:
            parsed = parse(b.question, today)
        except InvalidSearchAmount:
            return dict(
                reply="Проверьте границы и укажите одну валюту. Например: «Найди счета от 100 до 500 евро».",
                sources=[],
                total=0,
                localReport=True,
            )
        except InvalidSearchDate:
            return dict(
                reply="Проверьте даты. Например: «Найди счета с 1 по 15 марта 2026».",
                sources=[],
                total=0,
                localReport=True,
            )
        if parsed:
            filters, name = parsed
            return search(c, u.id, id, filters, b.offset, b.timezone_minutes, name)
        if not b.ai:
            return chat(
                c, u.id, id, b.question, b.current, b.previous, b.offset, b.timezone_minutes
            )
        if not b.current or project_name(b.question):
            local = mailbox_report(c, u.id, id, b.question, b.offset, b.timezone_minutes)
            if local:
                return local | {"localReport": True}
        key = credential(c, u.id, b.ai)
        row = None
        if b.current:
            row = c.execute(select(m).where(m.c.account == id, m.c.id == b.current)).first()
            if not row:
                raise HTTPException(404, "Письмо недоступно")
            if not is_local(b.ai.base) and b.ai.approvedMail != row.id:
                raise HTTPException(403, "Подтвердите передачу этого письма модели.")
    throttle(request, u.email, "infer")
    try:
        reply = converse(b.ai, b.question, row, key)
    except Exception:
        raise HTTPException(503, "Модель не ответила. Попробуйте позже.") from None
    return {"reply": reply, "sources": []}


@app.get("/api/export")
def export(u=Depends(user)):
    with engine.connect() as c:
        boxes = c.execute(
            select(
                a.c.id,
                a.c.host,
                a.c.login,
                a.c.protocol,
                a.c.days,
                a.c.rules,
                a.c.replies,
                a.c.pixel,
                a.c.local_folders,
            ).where(a.c.owner == u.id)
        ).mappings()
        data = [dict(b) for b in boxes]
        for box in data:
            box["projects"] = project_list(c, box["id"])
            box["letters"] = [
                {key: value for key, value in r.items() if key != "scheduled_route"}
                for r in c.execute(select(letters).where(letters.c.account == box["id"])).mappings()
            ]
            box["events"] = [dict(r) for r in c.execute(calendar_rows(u.id, box["id"])).mappings()]
            rows = c.execute(select(m).join(a).where(a.c.owner == u.id, m.c.account == box["id"]))
            box["messages"] = [dict(r) for r in rows.mappings()]
            docs = c.execute(
                select(documents)
                .select_from(documents.join(m).join(a))
                .where(a.c.owner == u.id, m.c.account == box["id"])
            )
            box["documents"] = [dict(r) for r in docs.mappings()]
            box["memory"] = [dict(r) for r in c.execute(entries(u.id, box["id"])).mappings()]
    return JSONResponse(
        {"email": u.email, "accounts": data},
        headers={"Content-Disposition": "attachment; filename=openmail.json"},
    )


class SMTPConfig(BaseModel, extra="forbid"):
    host: str = Field(max_length=253)
    port: Literal[465, 587]
    sender: EmailStr
    login: str = Field(min_length=1, max_length=254, pattern=r"^[^\x00-\x1f]+$")
    password: str = Field(min_length=1, max_length=512, pattern=r"^[^\x00-\x1f]+$")


@app.post("/api/smtp/{id}")
def configure_smtp(id: str, request: Request, b: SMTPConfig | None = None, u=Depends(user)):
    with engine.connect() as db:
        row = account(db, id, u)
        if not row.host:
            raise HTTPException(400, "В демоящике нет отправки.")
    if b:
        throttle(request, u.email, "connect")
        b.host = b.host.strip().lower()
        if not permitted(b.host, "SMTP"):
            raise HTTPException(400, "Проверьте имя SMTP и список SMTP_HOSTS.")
        if not b.sender.isascii():
            raise HTTPException(400, "Для отправки нужен адрес латиницей.")
        try:
            custom_login(b.host, b.port, b.login, b.password).close()
        except Exception:
            raise HTTPException(
                400, "Не удалось войти в SMTP. Проверьте сервер, порт, TLS и данные входа."
            ) from None
    with engine.begin() as db:
        if not db.execute(
            a.update()
            .where(a.c.id == id, a.c.owner == u.id)
            .values(
                smtp_host=b.host if b else None,
                smtp_port=b.port if b else None,
                smtp_login=b.login if b else None,
                smtp_sender=b.sender if b else None,
                smtp_secret=cipher.encrypt(b.password.encode()).decode() if b else None,
            )
        ).rowcount:
            raise HTTPException(404)


class Credential(BaseModel):
    password: str = Field(min_length=1, max_length=512, pattern=r"^[^\x00-\x1f]+$")


@app.post("/api/credential/{id}")
def renew(id: str, b: Credential, request: Request, u=Depends(user)):
    throttle(request, u.email, "connect")
    with engine.begin() as c:
        row = account(c, id, u)
        if not row.host or row.oauth:
            raise HTTPException(400)
        c.execute(
            a.update()
            .where(a.c.id == id, a.c.owner == u.id)
            .values(
                secret=cipher.encrypt(b.password.encode()).decode(),
                lease=None,
                errors=0,
                due=now(),
                state="В очереди",
            )
        )


class BackupRequest(BaseModel, extra="forbid"):
    password: str = Field(max_length=256)


@app.post("/api/backup")
def make_backup(b: BackupRequest, request: Request, u=Depends(user)):
    state = getattr(app.state, "profile", None)
    if not state or not getattr(app.state, "desktop", False):
        raise HTTPException(404)
    throttle(request, u.email, "backup")
    if not backup.busy.acquire(blocking=False):
        raise HTTPException(409, "Копия уже создаётся.")
    try:
        with engine.connect() as c:
            hashed = c.scalar(select(users.c.password).where(users.c.id == u.id))
        if not hashed or not verify(hashed, b.password):
            raise HTTPException(403, "Проверьте пароль OpenMail.")
        return {"name": backup.snapshot(state, u.id, hashed, profile_key)}
    except backup.ProfileChanged:
        raise HTTPException(409, "Нужен профиль с одним аккаунтом и актуальным паролем.")
    except HTTPException:
        raise
    except OSError as exc:
        if exc.errno == errno.ENOSPC:
            raise HTTPException(507, "Недостаточно места для копии. Освободите место и повторите.")
        raise HTTPException(500, "Копия не создана. Проверьте доступ к папке.")
    except Exception:
        raise HTTPException(500, "Копия не создана. Проверьте свободное место и доступ к папке.")
    finally:
        backup.busy.release()


@app.post("/api/reconnect")
def reconnect(request: Request, u=Depends(user)):
    """Wake only idle desktop readers; never retry outbound delivery here."""
    if not getattr(app.state, "desktop", False):
        raise HTTPException(404)
    throttle(request, u.email, "reconnect")
    stamp = now()
    with engine.begin() as c:
        queued = c.execute(
            a.update()
            .where(
                a.c.owner == u.id,
                a.c.host != "",
                a.c.lease.is_(None),
                a.c.due.is_not(None),
                a.c.state.in_(["Готово", "Ошибка подключения или чтения"]),
                (a.c.errors > 0) | (func.coalesce(a.c.last_sync, 0) < stamp - 30),
            )
            .values(due=stamp, state="В очереди")
        ).rowcount
    return {"queued": queued}


@app.post("/api/accounts/{id}/{action}")
def manage(id: str, action: Literal["sync", "delete"], request: Request, u=Depends(user)):
    if action == "sync":
        throttle(request, u.email, "sync")
    with engine.begin() as c:
        row = account(c, id, u)
        if action == "delete":
            c.execute(a.delete().where(a.c.id == id))
        elif (
            row.host and row.due is not None and not row.lease and (row.last_sync or 0) < now() - 30
        ):
            c.execute(
                a.update()
                .where(a.c.id == id, a.c.lease.is_(None))
                .values(due=now(), state="В очереди")
            )


class FolderSync(BaseModel):
    folder: Literal["SENT", "ARCHIVE", "JUNK", "TRASH"]
    enabled: bool


@app.post("/api/folders/{id}")
def folder_sync(id: str, b: FolderSync, request: Request, u=Depends(user)):
    throttle(request, u.email, "folders")
    with engine.begin() as c:
        row = c.execute(select(a).where(a.c.id == id, a.c.owner == u.id).with_for_update()).first()
        if not row:
            raise HTTPException(404)
        folders = dict(row.folders or {})
        if not row.host:
            if b.enabled and not c.scalar(
                select(m.c.id).where(m.c.account == id, m.c.folder == b.folder).limit(1)
            ):
                sender, subject, body = {
                    "SENT": (
                        "Я",
                        "Re: Макеты для проекта «Орбита»",
                        "Спасибо, Анна! Оставим второй вариант. Комментарии пришлю в четверг. Сможете прислать исходники?",
                    ),
                    "ARCHIVE": ("Студия", "Итоги встречи", "Согласованы этапы запуска проекта."),
                    "JUNK": (
                        "Рассылка",
                        "Специальное предложение",
                        "Пример нежелательной рассылки.",
                    ),
                    "TRASH": ("Календарь", "Встреча отменена", "Старое приглашение на встречу."),
                }[b.folder]
                item = dict(
                    sender=sender,
                    subject=subject,
                    body=body,
                    files=[],
                    received=now(),
                    recipients="Анна Мирова" if b.folder == "SENT" else "demo@example.org",
                    thread="0" if b.folder == "SENT" else b.folder,
                )
                c.execute(m.insert().values(**record(id, "1", 1, False, item, b.folder)))
            folders[b.folder] = "ready" if b.enabled else "off"
            c.execute(a.update().where(a.c.id == id).values(folders=folders))
            return
        if row.due is None:
            raise HTTPException(409, "Сначала восстановите доступ к ящику")
        folders[b.folder] = "pending" if b.enabled else "off"
        c.execute(
            a.update()
            .where(a.c.id == id, a.c.owner == u.id)
            .values(
                folders=folders,
                lease=None,
                due=now(),
                state="В очереди",
                **({"move_candidates": {}} if b.folder == "ARCHIVE" else {}),
            )
        )


def mail_batches(id, owner, rules, compact, changes=None):
    with engine.connect() as c:
        scope = (m.c.account == id) & (a.c.owner == owner)
        if changes is not None:
            ids, threads = changes
            # A single OR can make SQLite scan the entire mailbox in date order.
            affected = select(m.c.id).where(m.c.id.in_(ids))
            if threads:
                affected = affected.union(
                    select(m.c.id).where(m.c.account == id, m.c.thread.in_(threads))
                )
            scope &= m.c.id.in_(affected)
        notes = c.execute(entries(owner, id)).all()
        groups = project_list(c, id) if compact else []
        result = c.execute(
            select(
                *(col for col in m.c if col.name not in ("folder", "unread")),
                m.c.folder.label("source_folder"),
                visible_folder.label("folder"),
                visible_unread.label("unread"),
            )
            .join(a)
            .where(scope)
            .order_by(m.c.received.desc(), m.c.id)
            .execution_options(yield_per=256)
        ).mappings()
        batches = ([dict(row) for row in batch] for batch in result.partitions(256))
        for rows in annotate_batches(batches, notes):
            apply_rules(rows, rules)
            if compact:
                for row in rows:
                    if groups and row["folder"] in ("INBOX", "ARCHIVE", "SENT"):
                        row["project_ids"] = [
                            p["id"] for p in groups if project_matches(row, p["terms"])
                        ]
                    for field in ("body", "epoch", "uid", "mime_sha256", "ews_id"):
                        row.pop(field, None)
            yield to_json(rows)


def mail_changes(c, box, cursor):
    log = schema.tables.get("mail_log")
    if log is None:
        return {}, None
    seq = c.scalar(select(func.max(log.c.seq)).where(log.c.account == box)) or 0
    headers = {"X-Mail-Cursor": str(seq), "Cache-Control": "no-store"}
    if not re.fullmatch(r"[0-9]{1,19}", cursor) or not 0 <= seq - int(cursor) <= 256:
        return headers, None
    if seq == int(cursor):
        return headers, ([], [])
    rows = c.execute(select(log).where(log.c.account == box, log.c.seq > int(cursor))).all()
    if any(row.mid is None for row in rows):
        return headers, None
    return headers, (sorted({r.mid for r in rows}), sorted({r.thread for r in rows if r.thread}))


@app.get("/api/mail/{id}")
def mail(id: str, request: Request, u=Depends(user)):
    compact = request.headers.get("accept") == "application/x-ndjson"
    with engine.connect() as c:
        if compact and c.dialect.name == "sqlite":
            # Read rules and cursor in the same snapshot. Later writes are replayed
            # on the next refresh even if already visible to the streaming query.
            c.exec_driver_sql("BEGIN")
        elif compact and c.dialect.name == "postgresql":
            c.execution_options(isolation_level="REPEATABLE READ")
        rules = account(c, id, u).rules
        if compact:
            headers, changes = mail_changes(c, id, request.headers.get("x-mail-cursor", ""))
    if compact:
        if changes is not None and not changes[0]:
            return Response(status_code=204, headers=headers)

        def stream():
            if changes is not None:
                yield to_json({"replace": changes[0]}) + b"\n"
            for batch in mail_batches(id, u.id, rules, True, changes):
                yield batch + b"\n"
            # A broken connection must not turn a partial mailbox into a complete one.
            yield b"null\n"

        return StreamingResponse(stream(), media_type="application/x-ndjson", headers=headers)
    output = BytesIO()
    output.write(b"[")
    for batch in mail_batches(id, u.id, rules, False):
        if output.tell() > 1:
            output.write(b",")
        output.write(batch[1:-1])
    output.write(b"]")
    return Response(output.getvalue(), media_type="application/json")


class BodySearch(BaseModel, extra="forbid"):
    text: str = Field(min_length=1, max_length=500)
    quick: bool = False


@app.post("/api/body-matches/{id}")
def body_matches(id: str, b: BodySearch, u=Depends(user)):
    def normalize(value):
        return value.lower().replace("ё", "е") if b.quick else value.lower()

    needle = normalize(b.text)
    stmt = select(m.c.id, m.c.body).join(a).where(a.c.owner == u.id, m.c.account == id)
    if b.quick:
        stmt = stmt.where(visible_folder.in_(["INBOX", "ARCHIVE", "SENT"]))
    with engine.connect() as c:
        account(c, id, u)
        return [
            mid
            for mid, body in c.execute(stmt.execution_options(yield_per=100))
            if needle in normalize(body or "")
        ]


@app.get("/api/message/{id}")
def read_message(id: str, u=Depends(user)):
    with engine.connect() as c:
        return {"body": source(c, id, u).body}


def source(c, id, u):
    row = c.execute(select(m).join(a).where(m.c.id == id, a.c.owner == u.id)).first()
    if not row:
        raise HTTPException(404)
    return row


class Edit(BaseModel):
    task: Literal["принято", "отклонено", "выполнено", "отменено"] | None = None
    draft: str | None = Field(default=None, max_length=12000)
    previous_draft: str | None = Field(default=None, max_length=12000)
    category: str | None = None


@app.post("/api/message/{id}")
def edit(id: str, b: Edit, u=Depends(user)):
    with engine.begin() as c:
        row = source(c, id, u)
        changes = b.model_dump(exclude_none=True, exclude={"previous_draft"})
        if b.category == "":
            changes["category"] = None
        if not changes or (b.category and b.category not in categories):
            raise HTTPException(400)
        if b.task and b.task not in {
            "предложено": ["принято", "отклонено"],
            "принято": ["выполнено", "отменено"],
        }.get(row.task, []):
            raise HTTPException(409)
        update = m.update().where(m.c.id == id, m.c.task == row.task)
        if b.previous_draft is not None:
            if set(changes) != {"draft"}:
                raise HTTPException(400)
            if (row.draft or "") == b.draft:
                return
            if (row.draft or "") != b.previous_draft:
                raise HTTPException(
                    409, "Черновик изменён в другой вкладке. Скопируйте текст и обновите страницу."
                )
            update = update.where(m.c.draft == row.draft)
        result = c.execute(update.values(**changes))
        if not result.rowcount:
            raise HTTPException(409)


class Prompt(BaseModel):
    connection: str = "server"
    base: str
    model: str
    style: str = Field(max_length=80)
    instructions: str = Field(max_length=500)
    consent: Literal[True]


@app.post("/api/infer/{id}")
def generate(id: str, b: Prompt, request: Request, u=Depends(user)):
    with engine.connect() as c:
        row = source(c, id, u)
        key = credential(c, u.id, b)
    throttle(request, u.email, "infer")
    try:
        result = infer(row, b.style, b.instructions, dict(base=b.base, model=b.model), key)
    except Exception:
        raise HTTPException(503, "Модель недоступна или цитата не подтверждена") from None
    with engine.begin() as c:
        source(c, id, u)
        c.execute(m.update().where(m.c.id == id).values(analysis=row.analysis | {"ai": result}))
    return result


if Path("web/dist").exists():

    @app.get("/", include_in_schema=False)
    @app.get("/oauth/google", include_in_schema=False)
    @app.get("/oauth/microsoft", include_in_schema=False)
    @app.get("/app", include_in_schema=False)
    @app.get("/login", include_in_schema=False)
    @app.get("/register", include_in_schema=False)
    def application():
        return FileResponse("web/dist/index.html")

    app.mount("/app", StaticFiles(directory="web/dist", html=True))
