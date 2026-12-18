"""Read-only Exchange Web Services over certificate-verified HTTPS."""

import base64
import hashlib
import socket
import ssl
import time
from datetime import UTC, datetime, timedelta
from http.client import HTTPSConnection
from xml.sax.saxutils import quoteattr

from defusedxml.ElementTree import fromstring

from .connector import (
    MAX_BYTES,
    AuthorizationExpired,
    FolderUnavailable,
    extract_attachment,
    parse,
    permitted,
    public_address,
)

NS = "http://schemas.microsoft.com/exchange/services/2006/"
FOLDERS = {"INBOX": "inbox", "SENT": "sentitems", "JUNK": "junkemail", "TRASH": "deleteditems"}
LIMIT = 4_000_000


class LargeMessage(Exception):
    pass


class ExchangeConnection(HTTPSConnection):
    def connect(self):
        if not permitted(self.host, "EWS"):
            raise ValueError()
        raw = socket.create_connection((public_address(self.host, 443), 443), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


class Exchange:
    def __init__(self, host, login, password, item_id=None):
        if ":" in login:
            raise ValueError()
        self.host = host
        self.auth = base64.b64encode(f"{login}:{password}".encode()).decode()
        self.item_id = item_id

    def request(self, action, body):
        xml = f"""<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"
          xmlns:m="{NS}messages" xmlns:t="{NS}types">
          <s:Header><t:RequestServerVersion Version="Exchange2013"/></s:Header>
          <s:Body>{body}</s:Body></s:Envelope>"""
        conn = ExchangeConnection(self.host, timeout=12, context=ssl.create_default_context())
        try:
            conn.request(
                "POST",
                "/EWS/Exchange.asmx",
                xml.encode(),
                {
                    "Content-Type": "text/xml; charset=utf-8",
                    "SOAPAction": f'"{NS}messages/{action}"',
                    "Authorization": "Basic " + self.auth,
                },
            )
            response = conn.getresponse()
            if response.status in (401, 403):
                raise AuthorizationExpired()
            if response.status != 200:
                raise OSError()
            data = response.read(LIMIT + 1)
            if len(data) > LIMIT:
                raise LargeMessage()
        finally:
            conn.close()
        root = fromstring(data, forbid_dtd=True)
        result = root.find(
            f"./{{*}}Body/{{*}}{action}Response/{{*}}ResponseMessages/{{*}}{action}ResponseMessage"
        )
        if result is None:
            raise ValueError()
        code = result.findtext("{*}ResponseCode")
        if code == "ErrorFolderNotFound":
            raise FolderUnavailable()
        if result.get("ResponseClass") != "Success" or code != "NoError":
            raise OSError()
        return result

    def find(self, folder, count):
        if folder not in FOLDERS:
            raise FolderUnavailable()
        result = self.request(
            "FindItem",
            f"""<m:FindItem Traversal="Shallow">
          <m:ItemShape><t:BaseShape>IdOnly</t:BaseShape><t:AdditionalProperties>
          <t:FieldURI FieldURI="item:DateTimeReceived"/><t:FieldURI FieldURI="item:Size"/>
          <t:FieldURI FieldURI="item:Subject"/><t:FieldURI FieldURI="message:IsRead"/>
          </t:AdditionalProperties></m:ItemShape>
          <m:IndexedPageItemView MaxEntriesReturned="{count}" Offset="0" BasePoint="Beginning"/>
          <m:SortOrder><t:FieldOrder Order="Descending"><t:FieldURI FieldURI="item:DateTimeReceived"/></t:FieldOrder></m:SortOrder>
          <m:ParentFolderIds><t:DistinguishedFolderId Id="{FOLDERS[folder]}"/></m:ParentFolderIds>
          </m:FindItem>""",
        )
        root = result.find("{*}RootFolder")
        if root is None or root.get("IncludesLastItemInRange") not in ("true", "false"):
            raise ValueError()
        items = root.find("{*}Items")
        total = int(root.attrib["TotalItemsInView"])
        if items is None or len(items) != min(count, total):
            raise ValueError()
        return items

    def raw(self, item_id):
        if not item_id or len(item_id) > 2048:
            raise ValueError()
        result = self.request(
            "GetItem",
            f"""<m:GetItem><m:ItemShape>
          <t:BaseShape>IdOnly</t:BaseShape><t:IncludeMimeContent>true</t:IncludeMimeContent>
          </m:ItemShape><m:ItemIds><t:ItemId Id={quoteattr(item_id)}/></m:ItemIds></m:GetItem>""",
        )
        item = result.find("./{*}Items/*")
        if item is None or item.find("{*}ItemId").get("Id") != item_id:
            raise ValueError()
        raw = base64.b64decode("".join(item.findtext("{*}MimeContent", "").split()), validate=True)
        if len(raw) > MAX_BYTES:
            raise LargeMessage()
        if not raw:
            raise ValueError()
        return raw

    def attachment(self, epoch, uid, part, name, folder="INBOX", digest=None):
        return extract_attachment(self.raw(self.item_id), part, name, digest)

    def scan(self, days, known, folder, deadline, high):
        # EWS IDs are opaque. Keep stable local integers for the notification cursor.
        prior = {row.ews_id: row.uid for row in known.values()}
        high = max([high, *prior.values()])
        flags, fresh = {}, {}
        since = datetime.now(UTC) - timedelta(days=days)
        for item in self.find(folder, 500):
            if item.find("{*}IsRead") is None:
                continue
            remote = item.find("{*}ItemId").attrib["Id"]
            date = datetime.fromisoformat(item.findtext("{*}DateTimeReceived"))
            if date < since:
                continue
            if not remote or len(remote) > 2048 or remote in prior and prior[remote] in flags:
                raise ValueError()
            if remote not in prior:
                high += 1
                prior[remote] = high
            uid = prior[remote]
            flags[uid] = item.findtext("{*}IsRead") == "false"
            if ("ews", uid) in known or len(fresh) >= 25:
                continue
            if time.monotonic() >= deadline:
                if not fresh:
                    raise TimeoutError()
                continue
            try:
                if int(item.findtext("{*}Size")) > MAX_BYTES:
                    raise LargeMessage()
                raw = self.raw(remote)
            except LargeMessage:
                parsed = parse(b"")
                parsed.update(
                    subject=item.findtext("{*}Subject", "")[:500],
                    received=int(date.timestamp()),
                    body="Размер письма превышает 2 МБ. Загружена только тема.",
                    mime_sha256="",
                )
            else:
                parsed = parse(raw)
                parsed["mime_sha256"] = hashlib.sha256(raw).hexdigest()
            fresh[uid] = dict(parsed, ews_id=remote)
        # Outside the bounded window, retain edits even if an item is no longer listed.
        return "ews", flags, fresh, {uid for _, uid in known if uid not in flags}
