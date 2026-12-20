"""Explicit SMTP submission. Never retry a transaction after DATA automatically."""

import smtplib
import socket
import ssl
from contextlib import suppress
from email.utils import formatdate, make_msgid

from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException

from .auth import cipher
from .connector import hosts, permitted, public_address

SERVERS = {
    "imap.yandex.ru": "smtp.yandex.ru",
    "imap.mail.ru": "smtp.mail.ru",
    "imap.gmail.com": "smtp.gmail.com",
}


def server(account):
    if not account.host and account.state == "Демо":
        return "demo"
    if account.smtp_host:
        if permitted(account.smtp_host, "SMTP"):
            return f"{account.smtp_host}:{account.smtp_port} · {account.smtp_sender}"
        return None
    if not account.oauth and account.host in hosts():
        return SERVERS.get(account.host)


class CustomSMTP(smtplib.SMTP):
    def _get_socket(self, host, port, timeout):
        if not permitted(host, "SMTP") or port not in (465, 587):
            raise ValueError()
        sock = socket.create_connection((public_address(host, port), port), timeout)
        if port == 465:
            return ssl.create_default_context().wrap_socket(sock, server_hostname=host)
        return sock


def custom_login(host, port, login, password):
    client = CustomSMTP(host, port, timeout=15, local_hostname="[127.0.0.1]")
    try:
        if port == 587:
            client.starttls(context=ssl.create_default_context())
        client.login(login, password)
        return client
    except Exception:
        client.close()
        raise


def envelope(msg, login):
    try:
        sender = validate_email(login, check_deliverability=False, allow_smtputf8=False).ascii_email
    except EmailNotValidError:
        raise HTTPException(422, "Для отправки нужен полный адрес ящика.") from None
    recipients = list(
        dict.fromkeys(
            address.addr_spec
            for key in ("To", "Cc", "Bcc")
            if key in msg
            for address in msg[key].addresses
        )
    )
    if not 1 <= len(recipients) <= 50:
        raise HTTPException(422, "Укажите от 1 до 50 получателей.")
    del msg["Bcc"]
    del msg["X-Unsent"]
    msg["From"] = sender
    msg["Date"] = formatdate(usegmt=True)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[1])
    return sender, recipients, msg.as_bytes()


def submit(host, account, sender, recipients, data):
    if host == "demo":
        return "demo"
    client = None
    transmitting = False
    try:
        if account.smtp_host:
            client = custom_login(
                account.smtp_host,
                account.smtp_port,
                account.smtp_login,
                cipher.decrypt(account.smtp_secret.encode()).decode(),
            )
        else:
            client = smtplib.SMTP_SSL(
                host,
                465,
                timeout=15,
                context=ssl.create_default_context(),
                local_hostname="[127.0.0.1]",
            )
            client.login(account.login, cipher.decrypt(account.secret.encode()).decode())
        if client.mail(sender)[0] != 250:
            return "failed"
        for address in recipients:
            if client.rcpt(address)[0] not in (250, 251, 252):
                return "failed"
        transmitting = True
        code, _ = client.data(data)
        if code == 250:
            return "accepted"
        return "failed" if 400 <= code < 600 else "unknown"
    except smtplib.SMTPDataError as exc:
        return "failed" if 400 <= exc.smtp_code < 600 else "unknown"
    except Exception:
        return "unknown" if transmitting else "failed"
    finally:
        if client:
            with suppress(OSError):
                client.close()
