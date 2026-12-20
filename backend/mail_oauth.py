"""Authorization code + PKCE for IMAP. No provider URLs come from the browser."""

import base64
import hashlib
import json
import os
import secrets
from typing import Literal
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .auth import cipher, digest, now, throttle, token, user
from .connector import AuthorizationExpired, Imap, hosts, suggested_host
from .db import accounts as a
from .db import engine
from .db import oauth_requests as flows

router = APIRouter(prefix="/api/oauth")
Provider = Literal["google", "microsoft"]
MS = "https://login.microsoftonline.com/common/oauth2/v2.0/"
SERVICES = {
    "google": (
        "imap.gmail.com",
        "https://accounts.google.com/o/oauth2/v2/auth",
        "https://oauth2.googleapis.com/token",
        "https://mail.google.com/",
    ),
    "microsoft": (
        "outlook.office365.com",
        MS + "authorize",
        MS + "token",
        "offline_access https://outlook.office.com/IMAP.AccessAsUser.All",
    ),
}


def credentials(name):
    prefix = name.upper() + "_OAUTH_"
    return os.getenv(prefix + "CLIENT_ID", ""), os.getenv(prefix + "CLIENT_SECRET", "")


def options():
    return {
        name: {
            "host": spec[0],
            "configured": bool(credentials(name)[0])
            and (name != "google" or bool(credentials(name)[1])),
        }
        for name, spec in SERVICES.items()
        if spec[0] in hosts()
    }


def redirect(request, name):
    if request.url.hostname not in ("localhost", "127.0.0.1") and request.url.scheme != "https":
        raise HTTPException(400, "Для OAuth используйте localhost или HTTPS")
    return str(request.base_url) + "oauth/" + name


def seal(value):
    return cipher.encrypt(json.dumps(value).encode()).decode()


def unseal(value):
    return json.loads(cipher.decrypt(value.encode()))


class Begin(BaseModel):
    provider: Provider
    login: EmailStr
    days: Literal[7, 30, 90] = 7
    client_id: str = Field(default="", max_length=256, pattern=r"^[a-zA-Z0-9._-]*$")
    client_secret: SecretStr = SecretStr("")
    reconnect: str | None = None


@router.post("/start")
def start(b: Begin, request: Request, u=Depends(user)):
    throttle(request, u.email, "connect")
    host, authorize, _, scope = SERVICES[b.provider]
    login = b.login.casefold()
    if host not in hosts() or suggested_host(login) not in (None, host):
        raise HTTPException(400, "Проверьте адрес и выбранного провайдера")
    client_id, secret = credentials(b.provider)
    if b.reconnect:
        with engine.connect() as db:
            row = db.execute(
                select(a).where(
                    a.c.id == b.reconnect,
                    a.c.owner == u.id,
                    a.c.oauth == b.provider,
                    a.c.login == login,
                    a.c.host == host,
                )
            ).first()
        if not row:
            raise HTTPException(404, "Ящик не найден")
        previous = unseal(row.secret)
        client_id, secret = previous["client_id"], previous["client_secret"]
    elif not client_id or (b.provider == "google" and not secret):
        client_id = b.client_id
        secret = b.client_secret.get_secret_value().strip() if b.provider == "google" else ""
    if not client_id or (b.provider == "google" and not secret) or len(secret) > 512:
        raise HTTPException(422, "Укажите параметры приложения OAuth")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    uri = redirect(request, b.provider)
    data = dict(
        client_id=client_id,
        client_secret=secret,
        redirect_uri=uri,
        code_verifier=verifier,
        login=login,
        days=b.days,
        reconnect=b.reconnect,
    )
    with engine.begin() as db:
        db.execute(flows.delete().where(flows.c.expires <= now()))
        db.execute(
            flows.insert().values(
                id=digest(token(request) + state),
                owner=u.id,
                expires=now() + 600,
                payload=seal(data),
            )
        )
    params = dict(
        client_id=client_id,
        redirect_uri=uri,
        response_type="code",
        scope=scope,
        login_hint=login,
        state=state,
        code_challenge=challenge,
        code_challenge_method="S256",
    )
    if b.provider == "google":
        params.update(access_type="offline", prompt="consent")
    return {"url": authorize + "?" + urlencode(params)}


def exchange(provider, app, **grant):
    data = {"client_id": app["client_id"], **grant}
    if app["client_secret"]:
        data["client_secret"] = app["client_secret"]
    response = httpx.post(SERVICES[provider][2], data=data, timeout=15, trust_env=False)
    if response.status_code in (400, 401) and response.json().get("error") in (
        "invalid_grant",
        "invalid_client",
        "interaction_required",
    ):
        raise AuthorizationExpired()
    response.raise_for_status()
    result = response.json()
    if not result.get("access_token") or result.get("token_type", "").lower() != "bearer":
        raise ValueError()
    return result


class Finish(BaseModel):
    provider: Provider
    state: str = Field(min_length=32, max_length=128)
    code: SecretStr


@router.post("/finish")
def finish(b: Finish, request: Request, u=Depends(user)):
    host = SERVICES[b.provider][0]
    with engine.begin() as db:
        payload = db.scalar(
            flows.delete()
            .where(
                flows.c.owner == u.id,
                flows.c.expires > now(),
                flows.c.id == digest(token(request) + b.state),
            )
            .returning(flows.c.payload)
        )
    if not payload:
        raise HTTPException(400, "Ссылка устарела. Начните подключение заново.")
    data = unseal(payload)
    if data["redirect_uri"] != redirect(request, b.provider) or host not in hosts():
        raise HTTPException(400, "Провайдер или адрес возврата изменился")
    if not b.code.get_secret_value():
        raise HTTPException(400, "Подключение отменено")
    try:
        tokens = exchange(
            b.provider,
            data,
            grant_type="authorization_code",
            redirect_uri=data["redirect_uri"],
            code=b.code.get_secret_value(),
            code_verifier=data["code_verifier"],
        )
        if not tokens.get("refresh_token"):
            raise AuthorizationExpired()
        with Imap(host, data["login"], tokens["access_token"], oauth=True).inbox():
            pass
    except AuthorizationExpired:
        raise HTTPException(
            403, "Проверьте выбранный аккаунт и разрешение IMAP. Войдите заново."
        ) from None
    except Exception:
        raise HTTPException(
            502, "Не удалось проверить доступ к почте. Проверьте OAuth и IMAP."
        ) from None
    secret = seal(
        dict(
            client_id=data["client_id"],
            client_secret=data["client_secret"],
            refresh_token=tokens["refresh_token"],
        )
    )
    ref = data["reconnect"] or secrets.token_hex(16)
    values = dict(secret=secret, errors=0, due=now(), lease=None, state="В очереди")
    try:
        with engine.begin() as db:
            if data["reconnect"]:
                if not db.execute(
                    a.update()
                    .where(
                        a.c.id == ref,
                        a.c.owner == u.id,
                        a.c.host == host,
                        a.c.login == data["login"],
                        a.c.oauth == b.provider,
                    )
                    .values(**values)
                ).rowcount:
                    raise HTTPException(404, "Ящик удалён")
            else:
                db.execute(
                    a.insert().values(
                        id=ref,
                        owner=u.id,
                        host=host,
                        oauth=b.provider,
                        login=data["login"],
                        days=data["days"],
                        **values,
                    )
                )
    except IntegrityError:
        raise HTTPException(409, "Этот ящик уже подключён") from None
    return ref


def mailbox(row):
    if getattr(row, "protocol", None) == "ews":
        from .ews import Exchange

        return Exchange(
            row.host,
            row.login,
            cipher.decrypt(row.secret.encode()).decode(),
            getattr(row, "ews_id", None),
        )
    if not row.oauth:
        return Imap(row.host, row.login, cipher.decrypt(row.secret.encode()).decode())
    if row.host != SERVICES[row.oauth][0] or row.host not in hosts():
        raise AuthorizationExpired()
    app = unseal(row.secret)
    result = exchange(
        row.oauth, app, grant_type="refresh_token", refresh_token=app["refresh_token"]
    )
    if result.get("refresh_token") and result["refresh_token"] != app["refresh_token"]:
        app["refresh_token"] = result["refresh_token"]
        with engine.begin() as db:
            db.execute(
                a.update()
                .where(a.c.id == row.id, a.c.secret == row.secret)
                .values(secret=seal(app))
            )
    return Imap(row.host, row.login, result["access_token"], oauth=True)
