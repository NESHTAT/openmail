"""Pure document decoders. Production calls this module only in the isolated process."""

import csv
import re
import stat
import subprocess
from io import BytesIO, StringIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from defusedxml.ElementTree import fromstring

MAX_FILE = 1_000_000
MAX_TEXT = 40_000
IMAGES = {"png": "PNG", "jpg": "JPEG", "jpeg": "JPEG"}
FORMATS = {"txt", "csv", "pdf", "docx", "xlsx", *IMAGES}
MAX_SCAN_PAGES = 3


def recognize(pixels):
    result = subprocess.run(
        ["/usr/bin/tesseract", "stdin", "stdout", "-l", "rus+eng", "--psm", "6"],
        input=pixels,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={"OMP_THREAD_LIMIT": "1"},
        check=True,
        timeout=5,
    )
    return result.stdout.decode().strip()


def image_text(kind, data):
    from PIL import Image, ImageOps

    with Image.open(BytesIO(data), formats=[IMAGES[kind]]) as image:
        if (
            image.width * image.height > 12_000_000
            or max(image.size) > 8192
            or getattr(image, "n_frames", 1) != 1
        ):
            raise ValueError()
        image.thumbnail((2200, 2200))
        image = ImageOps.exif_transpose(image)
        if image.has_transparency_data:
            rgba = image.convert("RGBA")
            image = Image.new("L", image.size, 255)
            image.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
        raw = BytesIO()
        image.convert("L").save(raw, format="PPM")
    return recognize(raw.getvalue())


def scan_pdf_page(data, number):
    page = str(number)
    raster = subprocess.run(
        [
            "/usr/bin/pdftoppm",
            "-f",
            page,
            "-l",
            page,
            "-singlefile",
            "-scale-to",
            "2000",
            "-gray",
            "-",
        ],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={},
        check=True,
        timeout=2,
    )
    return recognize(raster.stdout)


def validate_archive(archive):
    entries = archive.infolist()
    if len(entries) > 256 or sum(i.file_size for i in entries) > 8_000_000:
        raise ValueError()
    names = set()
    for entry in entries:
        name = entry.orig_filename.casefold()
        if (
            name in names
            or re.search(r"[\x00-\x1f:\\]|^/|(^|/)\.\.?(/|$)", name)
            or re.search(r"vbaproject|macrosheets|activex|embeddings/|externallinks/", name)
            or entry.flag_bits & 1
            or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
            or entry.file_size > 100 * max(1, entry.compress_size)
            or stat.S_ISLNK(entry.external_attr >> 16)
        ):
            raise ValueError()
        names.add(name)
    if b"macroenabled" in archive.read("[Content_Types].xml").lower():
        raise ValueError()


def xml(archive, name):
    return fromstring(archive.read(name), forbid_dtd=True)


def runs(element):
    return "".join(node.text or "" for node in element.iterfind(".//{*}t"))


def office(kind, data):
    with ZipFile(BytesIO(data)) as archive:
        validate_archive(archive)
        if kind == "docx":
            body = xml(archive, "word/document.xml").find("{*}body")
            for block in body:
                if block.tag.endswith("}p"):
                    yield runs(block)
                elif block.tag.endswith("}tbl"):
                    for row in block.findall("{*}tr"):
                        yield "\t".join(runs(cell) for cell in row.findall("{*}tc"))
            return
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = [runs(s) for s in xml(archive, "xl/sharedStrings.xml")]
        for path in sorted(archive.namelist()):
            if not re.fullmatch(r"xl/worksheets/sheet\d+\.xml", path):
                continue
            for row in xml(archive, path).iterfind(".//{*}row"):
                values = []
                for cell in row.findall("{*}c"):
                    value = cell.findtext("{*}v", "")
                    if cell.find("{*}f") is not None:
                        value = "[формула]"
                    elif cell.get("t") == "s":
                        if not value.isdecimal():
                            raise ValueError()
                        value = strings[int(value)]
                    elif cell.get("t") == "inlineStr":
                        value = runs(cell)
                    values.append(f"{cell.get('r', '')}: {value}")
                if values:
                    yield f"{path.split('/')[-1][:-4]} · " + "\t".join(values)


def lines(kind, data):
    if kind in {"txt", "csv"}:
        text = data.decode("utf-8-sig")
        if "\0" in text:
            raise ValueError()
        if kind == "txt":
            yield from text.splitlines()
        else:
            separator = (
                ";"
                if text.partition("\n")[0].count(";") > text.partition("\n")[0].count(",")
                else ","
            )
            for row in csv.reader(StringIO(text), delimiter=separator, strict=True):
                yield "\t".join(row)
    elif kind in IMAGES:
        text = image_text(kind, data)
        if text:
            yield f"[OCR]\n{text}"
    elif kind == "pdf":
        from pypdf import PdfReader

        if not data.startswith(b"%PDF-"):
            raise ValueError()
        pdf = PdfReader(BytesIO(data), strict=True)
        if pdf.is_encrypted or len(pdf.pages) > 50:
            raise ValueError()
        scans = 0
        for page_no, page in enumerate(pdf.pages, 1):
            text = page.extract_text()
            if text.strip():
                yield f"Страница {page_no}\n{text}"
            elif scans < MAX_SCAN_PAGES:
                scans += 1
                text = scan_pdf_page(data, page_no)
                if text:
                    yield f"Страница {page_no} [OCR]\n{text}"
            elif scans == MAX_SCAN_PAGES:
                scans += 1
                yield "[Лимит OCR: остальные страницы без текстового слоя пропущены]"
    else:
        yield from office(kind, data)


def extract(kind, data):
    if kind not in FORMATS or not 0 < len(data) <= MAX_FILE:
        raise ValueError()
    parts = []
    size = 0
    for line in lines(kind, data):
        if not line.strip():
            continue
        size += len(line) + 1
        parts.append(line)
        if size > MAX_TEXT:
            break
    text = "\n".join(parts).replace("\0", "").strip()
    if not text:
        raise ValueError()
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 14] + "\n[сокращено]"
