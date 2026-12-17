"""Account-specific model connections. Only server-defined destinations receive keys."""

import os
import re
import secrets

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool
from sqlalchemy import select

from .auth import cipher, now, throttle, upsert, user
from .db import engine, models, users
from .intelligence import LOCAL_MODELS, completion, is_local, provider

router = APIRouter(prefix="/api/models")
CATALOG = {
    "Groq": ("https://api.groq.com/openai/v1", ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]),
    "OpenAI": ("https://api.openai.com/v1", ["gpt-4.1-mini", "gpt-4.1"]),
    "Mistral": ("https://api.mistral.ai/v1", ["mistral-small-latest", "mistral-large-latest"]),
    "OpenRouter": ("https://openrouter.ai/api/v1", ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]),
    **{name: (base, []) for name, base in LOCAL_MODELS.items() if is_local(base)},
}


def active(db, owner):
    selected = db.scalar(select(users.c.active_model).where(users.c.id == owner))
    if selected is None and all(provider().values()):
        return {**provider(), "connection": "server", "local": is_local(provider()["base"])}
    if selected and selected != "local":
        row = db.execute(
            select(models.c.provider, models.c.model, models.c.chat_consent_at).where(
                models.c.owner == owner, models.c.id == selected
            )
        ).first()
        if row and row.provider in CATALOG:
            base = CATALOG[row.provider][0]
            return {
                "base": base,
                "model": row.model,
                "connection": selected,
                "local": is_local(base),
                "chatConsent": row.chat_consent_at is not None,
            }
    return {"base": "", "model": "", "connection": "local"}


def credential(db, owner, selection):
    config = active(db, owner)
    if (
        not config["base"]
        or config["base"] != selection.base
        or config["model"] != selection.model
        or config["connection"] != selection.connection
    ):
        raise HTTPException(409, "Настройки модели изменились. Обновите страницу.")
    if not config["local"] and config.get("chatConsent") is False:
        raise HTTPException(403, "Разрешите отправку сообщений в настройках ассистента.")
    if config["connection"] == "server":
        return os.getenv("AI_KEY", "")
    secret = db.scalar(
        select(models.c.secret).where(models.c.owner == owner, models.c.id == selection.connection)
    )
    if not secret:
        raise HTTPException(409, "Модель отключена")
    return cipher.decrypt(secret.encode()).decode()


@router.get("")
def connections(u=Depends(user)):
    with engine.connect() as db:
        items = db.execute(
            select(
                models.c.id,
                models.c.provider,
                models.c.model,
                models.c.chat_consent_at.is_not(None).label("chatConsent"),
            )
            .where(models.c.owner == u.id)
            .order_by(models.c.provider, models.c.model)
        ).mappings()
        return {
            "catalog": {
                name: {"base": base, "models": names, "local": is_local(base)}
                for name, (base, names) in CATALOG.items()
            },
            "server": provider() if all(provider().values()) else None,
            "items": [dict(row) for row in items],
            "active": active(db, u.id)["connection"],
        }


class Connect(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    model: str = Field(max_length=140, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]*$")
    key: SecretStr = SecretStr("")
    consent: StrictBool = False


@router.post("")
def connect(b: Connect, request: Request, u=Depends(user)):
    key = b.key.get_secret_value().strip()
    if b.provider not in CATALOG:
        raise HTTPException(422, "Неизвестный провайдер")
    local = is_local(CATALOG[b.provider][0])
    if not local and not b.consent:
        raise HTTPException(422, "Подтвердите отправку сообщений провайдеру")
    if (local and key) or (not local and not re.fullmatch(r"[!-~]{8,1024}", key)):
        raise HTTPException(422, "Проверьте провайдера и ключ API")
    if b.model.startswith(("gsk_", "sk-")) or (key and key in b.model):
        raise HTTPException(422, "В поле модели укажите её ID, не ключ")
    if (key.startswith("gsk_") and b.provider != "Groq") or (
        key.startswith("sk-or-") and b.provider != "OpenRouter"
    ):
        raise HTTPException(422, "Ключ не соответствует выбранному провайдеру")
    throttle(request, u.email, "models")
    try:
        completion(
            CATALOG[b.provider][0],
            {
                "model": b.model,
                "max_tokens": 512,
                "messages": [{"role": "user", "content": "Reply only with OK."}],
            },
            key,
        )
    except httpx.HTTPStatusError as exc:
        message = {
            401: "Провайдер отклонил ключ API",
            402: "Проверьте баланс у провайдера",
            403: "Нет доступа к модели",
            404: "Модель не найдена",
            429: "Лимит запросов исчерпан. Попробуйте позже.",
        }.get(exc.response.status_code, "Провайдер отклонил запрос. Проверьте модель.")
        raise HTTPException(422, message) from None
    except Exception:
        if local:
            raise HTTPException(
                503, "Проверьте запуск локального сервера и ID установленной модели."
            ) from None
        raise HTTPException(503, "Не удалось проверить модель. Настройки не изменены.") from None
    ref = secrets.token_hex(16)
    values = dict(
        id=ref,
        secret=cipher.encrypt(key.encode()).decode(),
        chat_consent_at=None if local else now(),
    )
    with engine.begin() as db:
        db.execute(users.update().where(users.c.id == u.id).values(active_model=ref))
        db.execute(
            upsert(models)
            .values(owner=u.id, provider=b.provider, model=b.model, **values)
            .on_conflict_do_update(index_elements=["owner", "provider", "model"], set_=values)
        )
    return {"id": ref}


class Permission(BaseModel):
    consent: StrictBool


@router.post("/{ref}/consent")
def permission(ref: str, b: Permission, u=Depends(user)):
    with engine.begin() as db:
        result = db.execute(
            models.update()
            .where(models.c.id == ref, models.c.owner == u.id, ~models.c.provider.in_(LOCAL_MODELS))
            .values(chat_consent_at=now() if b.consent else None)
        )
        if not result.rowcount:
            raise HTTPException(404, "Подключение не найдено")


@router.post("/{ref}/activate")
def activate(ref: str, u=Depends(user)):
    with engine.begin() as db:
        db.execute(select(users.c.id).where(users.c.id == u.id).with_for_update())
        if ref != "local" and not (ref == "server" and all(provider().values())):
            if not db.scalar(select(models.c.id).where(models.c.id == ref, models.c.owner == u.id)):
                raise HTTPException(404, "Подключение не найдено")
        db.execute(
            users.update()
            .where(users.c.id == u.id)
            .values(active_model=None if ref == "server" else ref)
        )


@router.post("/{ref}/delete")
def remove(ref: str, u=Depends(user)):
    with engine.begin() as db:
        selected = db.scalar(
            select(users.c.active_model).where(users.c.id == u.id).with_for_update()
        )
        if not db.execute(
            models.delete().where(models.c.id == ref, models.c.owner == u.id)
        ).rowcount:
            raise HTTPException(404, "Подключение не найдено")
        if selected == ref:
            db.execute(users.update().where(users.c.id == u.id).values(active_model="local"))
