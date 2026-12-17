import hashlib
import hmac
import os
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from .db import codes, engine, limits, sessions, users

router = APIRouter(prefix="/api")
key = os.environ["OPENMAIL_KEY"].encode()
cipher = Fernet(key)
hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_hex())
upsert = pg_insert if engine.dialect.name == "postgresql" else sqlite_insert


def now():
    return int(time.time())


def digest(s):
    return hmac.new(key, s.encode(), hashlib.sha256).hexdigest()


def token(request):
    return digest(request.cookies.get("om", ""))


def user(request: Request):
    with engine.connect() as c:
        row = c.execute(
            select(users.c.id, users.c.email)
            .join(sessions)
            .where(sessions.c.id == token(request), sessions.c.expires > now())
        ).first()
    if not row:
        raise HTTPException(401, "Войдите в аккаунт")
    return row


def throttle(request, address, action):
    window = now() // 600
    with engine.begin() as c:
        c.execute(limits.delete().where(limits.c.expires < now()))
        for value, maximum in [(request.client.host, 40), (address, 5 if action == "code" else 10)]:
            id = digest(f"{action}:{window}:{value}")
            stmt = upsert(limits).values(id=id, n=1, expires=(window + 1) * 600)
            n = c.scalar(
                stmt.on_conflict_do_update(
                    index_elements=["id"], set_={"n": limits.c.n + 1}
                ).returning(limits.c.n)
            )
            if n > maximum:
                raise HTTPException(429, "Повторите через 10 минут")


class Code(BaseModel):
    email: EmailStr
    action: Literal["register", "reset"]


@router.get("/auth-options")
def auth_options():
    return {"email_codes": bool(os.getenv("OTP_SMTP_HOST"))}


def deliver(address, code):
    host = os.environ["OTP_SMTP_HOST"]
    msg = EmailMessage()
    msg["From"] = os.environ["OTP_SMTP_FROM"]
    msg["To"] = address
    msg["Subject"] = "OpenMail"
    msg.set_content(f"OpenMail: {code} (10 min)")
    with smtplib.SMTP_SSL(host, 465, timeout=10, context=ssl.create_default_context()) as smtp:
        smtp.login(os.environ["OTP_SMTP_LOGIN"], os.environ["OTP_SMTP_PASSWORD"])
        smtp.send_message(msg)


@router.post("/code")
def issue(body: Code, request: Request):
    if not auth_options()["email_codes"]:
        raise HTTPException(403, "Отправка кодов отключена")
    email = body.email.casefold()
    throttle(request, email, "code")
    challenge = digest(body.action + email)
    pin = f"{secrets.randbelow(100000000):08}"
    with engine.begin() as c:
        c.execute(codes.delete().where(codes.c.expires < now()))
        exists = c.scalar(select(users.c.id).where(users.c.email == email))
        if bool(exists) != (body.action == "reset"):
            return
        values = dict(digest=digest(challenge + pin), tries=5, expires=now() + 600)
        c.execute(
            upsert(codes)
            .values(id=challenge, **values)
            .on_conflict_do_update(index_elements=["id"], set_=values)
        )
    try:
        deliver(email, pin)
    except OSError:
        raise HTTPException(503, "Сервис кодов недоступен") from None


class Credentials(BaseModel):
    email: EmailStr
    action: Literal["register", "login", "reset"]
    password: str = Field(min_length=12, max_length=256)
    code: str = Field(default="", max_length=8)


def verify(encoded, plain):
    try:
        return hasher.verify(encoded, plain)
    except VerifyMismatchError:
        return False


def consume_code(challenge, code):
    with engine.begin() as c:
        saved = c.scalar(
            codes.update()
            .where(codes.c.id == challenge, codes.c.expires > now(), codes.c.tries > 0)
            .values(tries=codes.c.tries - 1)
            .returning(codes.c.digest)
        )
        valid = saved and hmac.compare_digest(saved, digest(challenge + code))
        if valid:
            c.execute(codes.delete().where(codes.c.id == challenge))
        return valid


@router.post("/auth")
def auth(body: Credentials, request: Request, response: Response):
    email = body.email.casefold()
    throttle(request, email, "auth")
    email_codes = auth_options()["email_codes"]
    if body.action == "reset" and not email_codes:
        raise HTTPException(403, "Восстановление по почте отключено")
    failure = HTTPException(
        401, "Проверьте адрес и пароль" if not email_codes else "Проверьте адрес, пароль или код"
    )
    if email_codes and body.action != "login":
        challenge = digest(body.action + email)
        if not consume_code(challenge, body.code):
            raise failure
    raw = secrets.token_urlsafe(32)
    with engine.begin() as c:
        row = c.execute(select(users).where(users.c.email == email).with_for_update()).first()
        if body.action == "register":
            uid = secrets.token_hex(16)
            created = c.scalar(
                upsert(users)
                .values(id=uid, email=email, password=hasher.hash(body.password))
                .on_conflict_do_nothing(index_elements=["email"])
                .returning(users.c.id)
            )
            if not created:
                raise HTTPException(409, "Аккаунт с таким адресом уже есть. Войдите с паролем.")
        else:
            if body.action == "login" and not verify(row.password if row else dummy, body.password):
                raise failure
            if not row:
                raise failure
            uid = row.id
            if body.action == "reset":
                c.execute(
                    users.update()
                    .where(users.c.id == uid)
                    .values(password=hasher.hash(body.password))
                )
                c.execute(sessions.delete().where(sessions.c.owner == uid))
        c.execute(sessions.delete().where(sessions.c.expires <= now()))
        c.execute(sessions.insert().values(id=digest(raw), owner=uid, expires=now() + 86400 * 7))
    response.delete_cookie("om", path="/")  # Expire the original site-wide cookie.
    response.set_cookie(
        "om",
        raw,
        path="/api",
        httponly=True,
        secure=os.getenv("OPENMAIL_HTTPS", "1") == "1",
        samesite="strict",
        max_age=86400 * 7,
    )


@router.post("/logout")
def logout(request: Request, response: Response, all_sessions: bool = False, u=Depends(user)):
    with engine.begin() as c:
        c.execute(
            sessions.delete().where(
                sessions.c.owner == u.id if all_sessions else sessions.c.id == token(request)
            )
        )
    response.delete_cookie("om", path="/api")
    response.delete_cookie("om", path="/")


@router.get("/sessions")
def active_sessions(request: Request, u=Depends(user)):
    with engine.connect() as c:
        rows = c.execute(
            select(sessions)
            .where(sessions.c.owner == u.id, sessions.c.expires > now())
            .order_by(sessions.c.expires.desc())
        )
        return [
            {"ref": digest(r.id), "current": r.id == token(request), "expires": r.expires}
            for r in rows
        ]


@router.post("/sessions/{ref}")
def revoke(ref: str, request: Request, u=Depends(user)):
    with engine.begin() as c:
        for id in c.scalars(select(sessions.c.id).where(sessions.c.owner == u.id)):
            if id != token(request) and digest(id) == ref:
                c.execute(sessions.delete().where(sessions.c.owner == u.id, sessions.c.id == id))
                return
    raise HTTPException(404)


class LoginChange(BaseModel):
    email: EmailStr
    password: str = Field(max_length=256)
    code: str = Field(default="", max_length=8)


@router.post("/login-email")
def change_login(body: LoginChange, request: Request, response: Response, u=Depends(user)):
    email = body.email.casefold()
    throttle(request, u.email, "auth")
    if email == u.email:
        raise HTTPException(422, "Укажите другой адрес")
    with engine.connect() as c:
        hashed = c.scalar(select(users.c.password).where(users.c.id == u.id))
    if not hashed or not verify(hashed, body.password):
        raise HTTPException(403, "Неверный пароль")
    if auth_options()["email_codes"]:
        challenge = digest("change-login:" + u.id + ":" + email)
        if not body.code:
            throttle(request, email, "code")
            pin = f"{secrets.randbelow(100000000):08}"
            values = dict(digest=digest(challenge + pin), tries=5, expires=now() + 600)
            with engine.begin() as c:
                c.execute(
                    upsert(codes)
                    .values(id=challenge, **values)
                    .on_conflict_do_update(index_elements=["id"], set_=values)
                )
            try:
                deliver(email, pin)
            except Exception:
                raise HTTPException(503, "Не удалось отправить код") from None
            return {"verify": True}
        if not consume_code(challenge, body.code):
            raise HTTPException(403, "Неверный или просроченный код")
    try:
        with engine.begin() as c:
            result = c.execute(
                users.update()
                .where(users.c.id == u.id, users.c.email == u.email, users.c.password == hashed)
                .values(email=email)
            )
            if not result.rowcount:
                raise HTTPException(409, "Войдите заново")
            c.execute(
                codes.delete().where(
                    codes.c.id.in_(
                        [
                            digest(action + address)
                            for action in ("register", "reset")
                            for address in (email, u.email)
                        ]
                    )
                )
            )
            c.execute(sessions.delete().where(sessions.c.owner == u.id))
    except IntegrityError:
        raise HTTPException(409, "Адрес уже используется") from None
    response.delete_cookie("om", path="/api")
    response.delete_cookie("om", path="/")
    return {"verify": False}


class Password(BaseModel):
    password: str = Field(max_length=256)
    new: str | None = Field(default=None, min_length=12, max_length=256)


@router.post("/security")
def security(
    body: Password, request: Request, response: Response, delete: bool = False, u=Depends(user)
):
    throttle(request, u.email, "auth")
    with engine.begin() as c:
        if not verify(
            c.scalar(select(users.c.password).where(users.c.id == u.id).with_for_update()),
            body.password,
        ):
            raise HTTPException(403, "Неверный пароль")
        if delete:
            c.execute(
                codes.delete().where(
                    codes.c.id.in_([digest(a + u.email) for a in ("register", "reset")])
                )
            )
            c.execute(users.delete().where(users.c.id == u.id))
        elif body.new:
            c.execute(
                users.update().where(users.c.id == u.id).values(password=hasher.hash(body.new))
            )
            c.execute(sessions.delete().where(sessions.c.owner == u.id))
        else:
            raise HTTPException(422, "Введите новый пароль")
    response.delete_cookie("om", path="/api")
    response.delete_cookie("om", path="/")
