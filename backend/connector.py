import hashlib
import imaplib
import ipaddress
import os
import re
import socket
import ssl
import time
from collections.abc import Set
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from typing import Protocol

from bs4 import BeautifulSoup

MAX_BYTES = 2_000_000
PROVIDERS = {
    "imap.yandex.ru": ["yandex.ru", "ya.ru", "yandex.com", "yandex.kz", "yandex.by"],
    "imap.mail.ru": ["mail.ru", "inbox.ru", "list.ru", "bk.ru", "internet.ru"],
    "imap.gmail.com": ["gmail.com", "googlemail.com"],
    "outlook.office365.com": ["outlook.com", "hotmail.com", "live.com", "msn.com"],
}


def suggested_host(login):
    user, _, domain = login.strip().lower().partition("@")
    if user:
        return next((host for host, domains in PROVIDERS.items() if domain in domains), None)


class AuthorizationExpired(Exception):
    pass


class FolderUnavailable(Exception):
    pass


# Use SPECIAL-USE first. Never treat Gmail's All Mail as an archive:
# it includes both INBOX and sent messages.
FOLDERS = {
    "SENT": ("sent", "sent items", "sent messages"),
    "ARCHIVE": ("archive", "archives"),
    "JUNK": ("junk", "spam", "junk email"),
    "TRASH": ("trash", "deleted items", "bin"),
}


def folder_name(client, role):
    matches = {}
    for line in ok(client.list()) or []:
        if not isinstance(line, bytes):
            continue
        parts = re.fullmatch(rb'\(([^)]*)\) (?:NIL|"[^"]*") (.+)', line)
        if not parts:
            continue
        flags = parts[1].lower().split()
        if b"\\noselect" in flags or b"\\all" in flags:
            continue
        raw = parts[2]
        if raw.startswith(b'"') and raw.endswith(b'"'):
            raw = re.sub(rb'\\(["\\])', rb"\1", raw[1:-1])
        if not re.fullmatch(rb"[\x20-\x7e]{1,512}", raw) or raw.upper() == b"INBOX":
            continue
        name = raw.decode("ascii")
        roles = [key for key in FOLDERS if ("\\" + key.lower()).encode() in flags]
        if roles == [role]:
            matches[name] = 2
        elif not roles and name.lower() in FOLDERS[role]:
            matches[name] = 1
    best = [name for name, rank in matches.items() if rank == max(matches.values())]
    if len(best) != 1:
        raise FolderUnavailable()
    return best[0]


class Connector(Protocol):
    def snapshot(
        self,
        days: int,
        known: set[tuple[str, int]],
        folder: str = "INBOX",
        deadline: float | None = None,
        recheck: Set[tuple[str, int]] = frozenset(),
    ) -> tuple[str, dict[int, bool], dict[int, dict], set[int]]: ...


def hosts():
    return [h.strip().lower() for h in os.getenv("IMAP_HOSTS", "").split(",") if h.strip()]


def desktop_custom_imap():
    return os.getenv("OPENMAIL_DESKTOP_CUSTOM_IMAP") == "1"


def custom_host(host):
    if not 1 <= len(host) <= 253 or host in PROVIDERS:
        return False
    labels = host.split(".")
    return (
        len(labels) >= 2
        and labels[-1].isalpha()
        and len(labels[-1]) >= 2
        and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", s) for s in labels)
    )


def resolve(host):
    allowed = host in hosts() or (desktop_custom_imap() and custom_host(host))
    if not allowed or not re.fullmatch(r"[a-z0-9.-]+", host):
        raise ValueError()
    return public_address(host, 993)


def permitted(host, protocol):
    setting = os.getenv(protocol + "_HOSTS")
    return custom_host(host) and (
        desktop_custom_imap()
        if setting is None
        else host in [s.strip().lower() for s in setting.split(",")]
    )


def public_address(host, port):
    addresses = [
        ipaddress.ip_address(x[4][0])
        for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    ]
    if not addresses or any(
        not ip.is_global or ip.is_multicast or getattr(ip, "ipv4_mapped", None) for ip in addresses
    ):
        raise ValueError()
    return str(addresses[0])


class Pinned(imaplib.IMAP4_SSL):
    def read(self, size):
        if size < 0 or size > MAX_BYTES:
            raise OSError("literal too large")
        return super().read(size)

    def _create_socket(self, timeout):
        raw = socket.create_connection((resolve(self.host), 993), timeout)
        return self.ssl_context.wrap_socket(raw, server_hostname=self.host)


def parse(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError()
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    part = msg.get_body(preferencelist=("plain", "html"))
    body = ""
    if part:
        try:
            body = part.get_content()
        except LookupError:
            body = part.get_payload(decode=True).decode(errors="replace")
        if part.get_content_type() == "text/html":
            body = BeautifulSoup(body, "html.parser").get_text(" ", strip=True)
    try:
        received = int(parsedate_to_datetime(str(msg["Date"])).timestamp())
    except (ValueError, TypeError, OverflowError, OSError):
        received = 0
    refs = re.findall(
        r"<[^<>]+>",
        str(msg.get("References") or msg.get("In-Reply-To") or msg.get("Message-ID") or ""),
    )
    return dict(
        sender=str(msg.get("From", ""))[:500],
        recipients=str(msg.get("To", ""))[:500],
        subject=str(msg.get("Subject", ""))[:500],
        received=received,
        thread=refs[0][:500] if refs else "",
        body=body.replace("\0", "")[:60000],
        files=[str(p.get_filename())[:250] for p in msg.walk() if p.get_filename()][:100],
    )


def ok(response):
    status, data = response
    if status != "OK":
        raise OSError()
    return data


class Imap:
    def __init__(self, host, login, password, *, oauth=False):
        self.credentials = (host, login, password)
        self.oauth = oauth

    @contextmanager
    def inbox(self, folder="INBOX"):
        host, login, password = self.credentials
        with Pinned(host, 993, ssl_context=ssl.create_default_context(), timeout=12) as client:
            try:
                if self.oauth:
                    auth = f"user={login}\x01auth=Bearer {password}\x01\x01".encode()
                    ok(client.authenticate("XOAUTH2", lambda challenge: b"" if challenge else auth))
                else:
                    ok(client.login(client._quote(login), password))
            except imaplib.IMAP4.abort:
                raise
            except imaplib.IMAP4.error:
                raise AuthorizationExpired() from None
            name = "INBOX" if folder == "INBOX" else folder_name(client, folder)
            ok(client.select(name if folder == "INBOX" else client._quote(name), readonly=True))
            epoch = client.response("UIDVALIDITY")[1][0].decode()
            if not epoch.isdigit():
                raise ValueError()
            if folder != "INBOX":
                epoch = hashlib.sha256(name.encode()).hexdigest() + ":" + epoch
            yield client, epoch

    @staticmethod
    def fetch(client, uid, field=""):
        parts = ok(client.uid("FETCH", str(uid), f"(UID BODY.PEEK[{field}]<0.{MAX_BYTES}>)"))
        for item in parts:
            if isinstance(item, tuple) and re.search(
                rb"\bUID " + str(uid).encode() + rb"\b", item[0]
            ):
                return item[1]
        raise OSError()

    def attachment(self, epoch, uid, part, name, folder="INBOX", digest=None):
        with self.inbox(folder) as (client, current):
            if epoch != current:
                raise ValueError()
            raw = self.fetch(client, uid)
        return extract_attachment(raw, part, name, digest)

    def snapshot(self, days, known, folder="INBOX", deadline=None, recheck=frozenset()):
        deadline = deadline or time.monotonic() + 120
        with self.inbox(folder) as (client, epoch):
            start = datetime.now(UTC) - timedelta(days=days)
            since = imaplib.Time2Internaldate(start)[1:12].strip()
            ids = sorted(
                map(int, ok(client.uid("SEARCH", None, "SINCE", since, "UNDELETED"))[0].split())
            )[-500:]
            # A bounded search cannot prove deletion. Confirm missing UIDs in the
            # same epoch before letting the worker discard any local edits.
            outside = sorted({uid for old, uid in known if old == epoch}.difference(ids))
            retained = set()
            for offset in range(0, len(outside), 100):
                group = outside[offset : offset + 100]
                found = ok(
                    client.uid("SEARCH", None, "UID", ",".join(map(str, group)), "UNDELETED")
                )[0]
                retained.update(set(map(int, found.split())).intersection(group))
            flags = {}
            fresh = {}
            if ids:
                data = ok(client.uid("FETCH", ",".join(map(str, ids)), "(UID FLAGS RFC822.SIZE)"))
                for line in data:
                    if not isinstance(line, bytes):
                        continue
                    match = re.search(rb"\bUID (\d+)", line)
                    if not match:
                        continue
                    uid = int(match[1])
                    size = int(re.search(rb"RFC822.SIZE (\d+)", line)[1])
                    flags[uid] = b"\\Seen" not in imaplib.ParseFlags(line)
                    if ((epoch, uid) in known and (epoch, uid) not in recheck) or len(fresh) >= 25:
                        continue
                    if time.monotonic() > deadline:
                        if not fresh:
                            raise TimeoutError()
                        # Finish validating the flag set and keep completed downloads.
                        continue
                    field = "HEADER" if size > MAX_BYTES else ""
                    raw = self.fetch(client, uid, field)
                    if not field and len(raw) != size:
                        raise OSError("Incomplete IMAP message")
                    item = parse(raw)
                    # Empty marks header-only mail; NULL means not checked yet.
                    item["mime_sha256"] = "" if field else hashlib.sha256(raw).hexdigest()
                    if field:
                        item["body"] = "Размер письма превышает 2 МБ. Загружены только заголовки."
                    fresh[uid] = item
            if set(flags) != set(ids):
                raise OSError()
            return epoch, flags, fresh, retained


def extract_attachment(raw, part, name, digest=None):
    if digest and hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError()
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    files = [p for p in msg.walk() if p.get_filename()]
    if not 0 <= part < len(files) or files[part].get_filename() != name:
        raise ValueError()
    data = files[part].get_payload(decode=True)
    if not data or files[part].defects:
        raise ValueError()
    return data
