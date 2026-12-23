from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from sqlalchemy import select

from backend import sandbox
from backend.db import documents, engine
from backend.documents import extract
from backend.preview import preview


def archive(entries):
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        for path, body in entries.items():
            z.writestr(path, body)
    return out.getvalue()


def sample_pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(width=250, height=200)
    font = DictionaryObject(
        {
            NameObject("/" + k): NameObject("/" + v)
            for k, v in {"Type": "Font", "Subtype": "Type1", "BaseFont": "Helvetica"}.items()
        }
    )
    page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 14 Tf 10 100 Td (Project Orion) Tj ET")
    page[NameObject("/Contents")] = stream
    data = BytesIO()
    writer.write(data)
    return data.getvalue()


DOC = {
    "word/document.xml": '<document xmlns="urn:word"><body><p><r><t>Заявка</t></r></p><tbl><tr><tc><p><r><t>Срок</t></r></p></tc><tc><p><r><t>Май</t></r></p></tc></tr></tbl></body></document>'
}
SHEET = {
    "xl/sharedStrings.xml": '<sst xmlns="urn:x"><si><t>План</t></si></sst>',
    "xl/worksheets/sheet1.xml": '<worksheet xmlns="urn:x"><sheetData><row><c r="A1" t="s"><v>0</v></c><c r="B1"><f>1+2</f><v>3</v></c></row></sheetData></worksheet>',
}


def test_document_types():
    assert extract("docx", archive(DOC)) == "Заявка\nСрок\tМай"
    assert extract("xlsx", archive(SHEET)) == "sheet1 · A1: План\tB1: [формула]"
    assert extract("pdf", sample_pdf()) == "Страница 1\nProject Orion"
    assert extract("csv", b'Name,Note\nA,"a,b"') == "Name\tNote\nA\ta,b"
    assert extract("txt", "Проект".encode()) == "Проект"
    assert len(extract("txt", b"a" * 50000)) <= 40000


def test_ocr_only_for_missing_text(monkeypatch):
    from backend import documents as parser

    reader = PdfWriter()
    reader.append(BytesIO(sample_pdf()))
    for _ in range(4):
        reader.add_blank_page(width=200, height=100)
    sample = BytesIO()
    reader.write(sample)
    calls = []

    def scan(data, page):
        calls.append(page)
        return "Счёт"

    monkeypatch.setattr(parser, "scan_pdf_page", scan)
    result = extract("pdf", sample.getvalue())
    assert calls == [2, 3, 4]
    assert "Project Orion" in result and "Страница 2 [OCR]\nСчёт" in result
    assert "Лимит OCR" in result


@pytest.mark.parametrize(
    "extra",
    [
        {"../untrusted": "x"},
        {"word/vbaProject.bin": "unused"},
        {"extra.txt": "0" * 250000},
        {"word/document.xml": "<!DOCTYPE a><document/>"},
        {f"x{i}": "a" for i in range(260)},
    ],
)
def test_rejected_archives(extra):
    with pytest.raises(ValueError):
        extract("docx", archive(DOC | extra))


def test_size_and_format():
    for kind, body in [
        ("txt", b"0" * 1000001),
        ("exe", b"test"),
        ("txt", b"\0"),
        ("pdf", b"invalid"),
    ]:
        with pytest.raises(ValueError):
            extract(kind, body)


def test_preview_is_private_and_transient(register):
    create, _ = register
    c, other = create(), create("second@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    mid = c.get("/api/mail/" + box).json()[0]["id"]
    path = f"/api/documents/{mid}"
    assert other.post(path + "/0/preview").status_code == 404
    assert c.post(path + "/-1/preview").status_code == 404
    response = c.post(path + "/0/preview")
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["rows"][2] == ["Каталог", "03", "На проверке"]
    assert c.post(path + "/1/preview").json()["image"].startswith("data:image/jpeg;base64,")
    assert c.get(path).json() == []
    assert c.get("/api/export").json()["accounts"][0]["documents"] == []


def test_preview_limits_and_plain_content(monkeypatch):
    assert preview("csv", b'Name,Note\nA,"a,b"')["rows"][1] == ["A", "a,b"]
    assert preview("csv", b"x;y\n" * 201)["truncated"]
    assert preview("txt", b"<script>")["text"] == "<script>"
    assert preview("txt", b"a" * 40001)["truncated"]
    for kind, data in [
        ("png", b"<svg/>"),
        ("jpeg", b"\xff\xd8\xff\xc0"),
        ("txt", b"a" * 1000001),
        ("png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (5000).to_bytes(4, "big") * 2),
        ("csv", b"\0"),
        ("html", b"<script>"),
    ]:
        with pytest.raises(ValueError):
            preview(kind, data)
    monkeypatch.setattr(sandbox, "request", extract)
    assert preview("pdf", sample_pdf()) == {"text": "Страница 1\nProject Orion", "extracted": True}
    assert preview("docx", archive(DOC))["text"].startswith("Заявка")
    assert "[формула]" in preview("xlsx", archive(SHEET))["text"]


def test_desktop_indexes_csv_only_on_request(register, monkeypatch):
    create, _ = register
    c, other = create(), create("second@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    mid = c.get("/api/mail/" + box).json()[0]["id"]
    path = "/api/documents/" + mid
    calls = []

    def offline(kind, data):
        calls.append(kind)
        raise OSError()

    monkeypatch.setattr(sandbox, "request", offline)
    assert c.post(path + "/0").status_code == 503
    monkeypatch.setattr(c.app.state, "desktop", True, raising=False)
    assert other.post(path + "/0").status_code == 404
    assert c.post(path + "/0/preview").is_success
    assert c.get(path).json() == []
    assert c.post(path + "/0").is_success
    assert c.post(path + "/0").is_success
    (doc,) = c.get(path).json()
    assert "Каталог\t03\tНа проверке" in doc["text"]
    assert c.post(path + "/1").status_code == 503
    assert calls == ["csv", "jpg"]
    assert c.post(path + "/0/remove").is_success
    assert c.get(path).json() == []


def test_desktop_txt_api(register, monkeypatch):
    from backend import attachments

    create, _ = register
    c = create()
    box = c.post("/api/accounts", json={"demo": True}).json()
    path = "/api/documents/" + c.get("/api/mail/" + box).json()[0]["id"]
    data = b"\xff"
    monkeypatch.setattr(attachments, "load", lambda *args, **kwargs: ("txt", data))

    def offline(*args):
        raise OSError()

    monkeypatch.setattr(sandbox, "request", offline)
    assert c.post(path + "/0").status_code == 503
    monkeypatch.setattr(c.app.state, "desktop", True, raising=False)
    assert c.post(path + "/0").status_code == 422
    assert c.get(path).json() == []
    data = "Срок оплаты".encode()
    assert c.post(path + "/0").is_success
    assert c.get(path).json()[0]["text"] == "Срок оплаты"


def test_desktop_text_limits():
    from backend.attachments import desktop_text

    assert desktop_text("txt", "Кириллица".encode("utf-8-sig")) == "Кириллица"
    assert desktop_text("csv", b'"a,b,c";ID\nx;02') == "a,b,c\tID\nx\t02"
    assert desktop_text("csv", b"a;b\n" + b"x;" * 30 + b"y") == "a\tb\n[сокращено]"
    assert (
        desktop_text("csv", b'Name;Code;Note\nTest;02;"a;b"') == "Name\tCode\tNote\nTest\t02\ta;b"
    )
    assert desktop_text("csv", b"a;b\n" * 200).count("\n") == 199
    for bad in [b'a;"b', b"a;" * 30 + b"b"]:
        with pytest.raises(ValueError):
            desktop_text("csv", bad)
    assert desktop_text("txt", b"a" * 40000) == "a" * 40000
    for kind, data in [
        ("txt", b"x" * 40001),
        ("csv", b"a;b\n" * 201),
        ("csv", b"a;" * 29 + b"b\n" + b"x" * 39970),
    ]:
        result = desktop_text(kind, data)
        assert result.endswith("[сокращено]") and len(result) <= 40000
    for bad in [b" ", b"\0", b"\xff", b"x" * 1000001]:
        with pytest.raises(ValueError):
            desktop_text("txt", bad)


def test_isolated_search_and_removal(register, monkeypatch):
    create, _ = register
    c, other = create(), create("two@example.org")
    box = c.post("/api/accounts", json={"demo": True}).json()
    mid = c.get("/api/mail/" + box).json()[0]["id"]
    path = "/api/documents/" + mid
    monkeypatch.setattr(sandbox, "request", extract)
    assert other.post(path + "/0").status_code == 404
    assert c.post(path + "/-1").status_code == 404
    assert c.post(path + "/0").is_success
    assert other.get(path).status_code == 404
    assert other.post(path + "/0/remove").status_code == 404
    assert c.get("/api/export").json()["accounts"][0]["documents"][0]["message"] == mid

    def search():
        return c.post("/api/agent/" + box, json={"question": "Во вложениях: каталог"}).json()[
            "sources"
        ]

    assert search()[0]["id"] == mid and "Каталог" in search()[0]["text"]
    assert c.post(path + "/0/remove").is_success and search() == []
    assert c.post(path + "/0").is_success
    assert c.post("/api/accounts/" + box + "/delete").is_success
    with engine.connect() as db:
        assert not db.scalar(select(documents.c.message))
