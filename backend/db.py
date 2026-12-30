import os

from sqlalchemy import (
    JSON,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Table,
    UniqueConstraint,
    case,
    create_engine,
    event,
    func,
)
from sqlalchemy import BigInteger as I
from sqlalchemy import Column as C
from sqlalchemy import Text as T

engine = create_engine(
    os.getenv("DATABASE_URL", "sqlite:///openmail.db"), pool_pre_ping=True, hide_parameters=True
)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def enable_fk(db, _):
        db.execute("PRAGMA foreign_keys=ON")
        db.create_function("om_fold", 1, str.casefold, deterministic=True)


schema = MetaData()


def pk():
    return C("id", T, primary_key=True)


def owner():
    return C("owner", T, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)


users = Table(
    "users",
    schema,
    pk(),
    C("email", T, unique=True, nullable=False),
    C("password", T, nullable=False),
    C("active_model", T),
)
models = Table(
    "models",
    schema,
    pk(),
    owner(),
    C("provider", T, nullable=False),
    C("model", T, nullable=False),
    C("secret", T, nullable=False),
    C("chat_consent_at", I),
    UniqueConstraint("owner", "provider", "model"),
)
sessions = Table("sessions", schema, pk(), owner(), C("expires", I))
codes = Table("codes", schema, pk(), C("digest", T), C("expires", I), C("tries", I))
limits = Table("limits", schema, pk(), C("n", I), C("expires", I))
oauth_requests = Table(
    "oauth_requests",
    schema,
    pk(),
    owner(),
    C("expires", I, nullable=False),
    C("payload", T, nullable=False),
)
accounts = Table(
    "accounts",
    schema,
    pk(),
    owner(),
    C("host", T),
    C("login", T),
    C("protocol", T),
    C("smtp_host", T),
    C("smtp_port", I),
    C("smtp_login", T),
    C("smtp_sender", T),
    C("smtp_secret", T),
    C("oauth", T),
    C("folders", JSON),
    C("local_folders", JSON),
    C("move_candidates", JSON),
    C("inbox_cursor", JSON),
    C("rules", JSON),
    C("rules_revision", I, nullable=False, server_default="0"),
    C("replies", JSON),
    C("replies_revision", I, nullable=False, server_default="0"),
    C("pixel", JSON),
    C("pixel_revision", I, nullable=False, server_default="0"),
    C("secret", T),
    C("days", I),
    C("state", T),
    C("due", I),
    C("lease", T),
    C("errors", I),
    C("last_sync", I),
    UniqueConstraint("owner", "host", "login"),
)
projects = Table(
    "projects",
    schema,
    pk(),
    C("account", T, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True),
    C("name", T, nullable=False),
    C("terms", JSON, nullable=False),
    C("revision", I, nullable=False),
)
messages = Table(
    "messages",
    schema,
    pk(),
    C("account", T, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False),
    C("folder", T),
    C("epoch", T),
    C("uid", I),
    C("mime_sha256", T),
    C("ews_id", T),
    C("sender", T),
    C("recipients", T),
    C("subject", T),
    C("received", I),
    C("thread", T),
    C("body", T),
    C("files", JSON),
    C("unread", I),
    C("local_unread", I),
    C("local_folder", T),
    C("local_revision", I, nullable=False, server_default="0"),
    C("analysis", JSON),
    C("category", T),
    C("task", T),
    C("draft", T),
    UniqueConstraint("account", "folder", "epoch", "uid"),
)

Index("ix_mail_order", messages.c.account, messages.c.received.desc(), messages.c.id)
Index("ix_mail_thread", messages.c.account, messages.c.thread)

# Keep the provider's folder and flags intact for synchronization and MIME retrieval.
visible_folder = case(
    (messages.c.local_folder.like("local:%"), "ARCHIVE"),
    else_=func.coalesce(messages.c.local_folder, messages.c.folder),
)
visible_unread = func.coalesce(messages.c.local_unread, messages.c.unread)

letters = Table(
    "letters",
    schema,
    pk(),
    C("account", T, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True),
    C("content", JSON, nullable=False),
    C("recovered_subject", T),
    C("delivery", T),
    C("scheduled_at", I, index=True),
    C("scheduled_route", T),
    C("files", JSON, nullable=False),
    C("revision", I, nullable=False),
    C("updated", I, nullable=False),
)

events = Table(
    "events",
    schema,
    pk(),
    C("message", T, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, index=True),
    C("title", T, nullable=False),
    C("kind", T, nullable=False),
    C("day", T, nullable=False),
    C("clock", T),
    C("minutes", I, nullable=False),
    C("state", T, nullable=False),
    C("revision", I, nullable=False),
)

documents = Table(
    "documents",
    schema,
    C("message", T, ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True),
    C("part", I, primary_key=True),
    C("sha256", T, nullable=False),
    C("text", T, nullable=False),
    C("version", T, nullable=False),
)

memory = Table(
    "memory",
    schema,
    pk(),
    C("message", T, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, index=True),
    C("part", I),
    C("quote", T, nullable=False),
    C("note", T, nullable=False),
    C("kind", T, nullable=False),
    C("due", T),
    C("state", T, nullable=False),
    C("created", I, nullable=False),
    C("revision", I, nullable=False),
    ForeignKeyConstraint(
        ["message", "part"], ["documents.message", "documents.part"], ondelete="CASCADE"
    ),
)

# SQLite serializes writers, so the sequence also follows commit order.
if engine.dialect.name == "sqlite":
    from .mail_log import create_log, register_log

    mail_log = create_log(schema)
    event.listen(schema, "after_create", register_log)
elif engine.dialect.name == "postgresql":
    from .mail_log import create_log

    mail_log = create_log(schema, I)
    mail_clock = Table(
        "mail_clock",
        schema,
        C("account", T, ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True),
        C("seq", I, nullable=False),
    )
