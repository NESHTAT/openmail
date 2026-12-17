"""Check the real Compose boundary with synthetic, in-memory files only."""

import base64
import json
import subprocess
from io import BytesIO
from pathlib import Path

from PIL import Image

from tests.test_documents import DOC, SHEET, archive, sample_pdf

scan = Path("backend/demo-scan.jpg").read_bytes()
png = BytesIO()
pdf = BytesIO()
with Image.open(BytesIO(scan)) as image:
    image.save(png, format="PNG")
    image.save(pdf, format="PDF")

fixtures = [
    ("txt", b"fixture", "fixture"),
    ("csv", b"Name;Price\nItem;10", "Item\t10"),
    ("pdf", sample_pdf(), "Project Orion"),
    ("jpg", scan, "48321"),
    ("png", png.getvalue(), "пятницы"),
    ("pdf", pdf.getvalue(), "48321"),
    ("png", scan, None),
    ("jpeg", b"bad image", None),
    ("docx", archive(DOC), "Заявка"),
    ("xlsx", archive(SHEET), "План"),
    ("docx", archive(DOC | {"../bad": "x"}), None),
    ("xlsx", archive(SHEET | {"xl/vbaProject.bin": "unused"}), None),
    ("pdf", b"not a PDF", None),
    ("txt", b"still available", "still available"),
]


def compose(*args, data=None):
    subprocess.run(["docker", "compose", "exec", "-T", *args], input=data, text=True, check=True)


compose(
    "parser",
    "python",
    "-B",
    "-c",
    """
import os,socket
assert not set(os.environ).intersection({'AI_KEY','OPENMAIL_KEY','DATABASE_URL','OTP_SMTP_PASSWORD'})
assert os.geteuid()!=0 and not os.access('/app',os.W_OK)
# Docker Desktop also creates inactive tunnel devices in network_mode: none.
assert not any(int(open('/sys/class/net/'+name+'/flags').read(),16)&1
               for _,name in socket.if_nameindex() if name!='lo')
assert len(open('/proc/net/route').read().splitlines())==1
print('isolated parser: ok')
""",
)
compose(
    "api",
    "python",
    "-c",
    """
import base64, json,sys
from backend.sandbox import request
for kind,encoded,wanted in json.load(sys.stdin):
    try:
        result=request(kind,base64.b64decode(encoded))
    except ValueError:
        assert wanted is None,kind
    else:
        assert wanted and wanted in result,kind
    print(kind,'read' if wanted else 'rejected')
""",
    data=json.dumps(
        [(kind, base64.b64encode(raw).decode(), expected) for kind, raw, expected in fixtures]
    ),
)
