import base64
import socket
import threading
from datetime import UTC, datetime
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from defusedxml.ElementTree import fromstring
from sqlalchemy import update

from backend import ews, worker
from backend.db import accounts, engine


@pytest.fixture
def exchange(monkeypatch, mail_tls):
    msg = EmailMessage()
    msg["From"] = "team@example.org"
    msg["Subject"] = "Проверка EWS"
    msg.set_content("Добрый день")
    msg.add_attachment(b"abc", maintype="application", subtype="octet-stream", filename="plan.csv")
    state = dict(raw=msg.as_bytes(), read=False, calls=[], status=200)

    class Sink(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            assert self.path == "/EWS/Exchange.asmx"
            assert (
                base64.b64decode(self.headers["Authorization"].split()[1])
                == b"CORP\\demo:test-only"
            )
            root = fromstring(self.rfile.read(int(self.headers["Content-Length"])))
            request = root.find("./{*}Body/*")
            action = request.tag.split("}")[-1]
            state["calls"].append(action)
            self.send_response(state["status"])
            self.end_headers()
            if state["status"] != 200:
                return
            if action == "FindItem":
                assert request.find(".//{*}DistinguishedFolderId").get("Id") == "inbox"
                result = f"""<m:RootFolder TotalItemsInView="1" IncludesLastItemInRange="true">
                <t:Items><t:Message><t:ItemId Id="opaque+id="/>
                <t:DateTimeReceived>{datetime.now(UTC).isoformat()}</t:DateTimeReceived>
                <t:Size>1234</t:Size><t:IsRead>{str(state["read"]).lower()}</t:IsRead>
                </t:Message></t:Items></m:RootFolder>"""
            else:
                assert (
                    action == "GetItem" and request.find(".//{*}ItemId").get("Id") == "opaque+id="
                )
                result = f"""<m:Items><t:Message><t:ItemId Id="opaque+id="/>
                <t:MimeContent>{base64.b64encode(state["raw"]).decode()}</t:MimeContent>
                </t:Message></m:Items>"""
            self.wfile.write(
                f"""<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"
            xmlns:m="{ews.NS}messages" xmlns:t="{ews.NS}types"><s:Body>
            <m:{action}Response><m:ResponseMessages><m:{action}ResponseMessage ResponseClass="Success">
            <m:ResponseCode>NoError</m:ResponseCode>{result}
            </m:{action}ResponseMessage></m:ResponseMessages></m:{action}Response>
            </s:Body></s:Envelope>""".encode()
            )

    with HTTPServer(("127.0.0.1", 0), Sink) as sink:
        sink.socket = mail_tls.wrap_socket(sink.socket, server_side=True)
        connect = socket.create_connection
        monkeypatch.setattr(ews, "public_address", lambda host, port: "127.0.0.1")
        monkeypatch.setattr(
            socket, "create_connection", lambda addr, timeout: connect(sink.server_address, timeout)
        )
        thread = threading.Thread(target=sink.serve_forever, daemon=True)
        thread.start()
        try:
            yield state
        finally:
            sink.shutdown()
            thread.join()


def test_ews_read_sync_forward_and_access(register, exchange, monkeypatch):
    c = register[0]()
    params = dict(host="imap.example.org", protocol="ews", login=r"CORP\demo", password="test-only")
    monkeypatch.setenv("EWS_HOSTS", "")
    assert c.post("/api/accounts", json=params).status_code == 400
    assert not exchange["calls"]
    monkeypatch.setenv("EWS_HOSTS", "imap.example.org")
    exchange["status"] = 401
    assert c.post("/api/accounts", json=params).status_code == 400
    assert not c.get("/api/me").json()["accounts"]
    exchange["status"] = 200
    box = c.post("/api/accounts", json=params).json()
    assert worker.tick()
    (item,) = c.get("/api/mail/" + box).json()
    assert item["subject"] == "Проверка EWS" and item["unread"] == 1
    exchange["read"] = True
    with engine.begin() as db:
        db.execute(update(accounts).values(due=0))
    assert worker.tick()
    (again,) = c.get("/api/mail/" + box).json()
    assert again["id"] == item["id"] and not again["unread"]
    assert exchange["calls"].count("GetItem") == 1
    preview = f"/api/documents/{item['id']}/0/preview"
    assert c.post(preview).json() == {"rows": [["abc"]]}
    url = f"/api/letters/{box}/prepare/{item['id']}?mode=forward"
    assert c.post(url).json()["files"][0]["data"] == "YWJj"
    exchange["raw"] += b"changed"
    assert c.post(preview).status_code == 409
    assert c.post(url).status_code == 409
    assert set(exchange["calls"]) == {"FindItem", "GetItem"}
