"""Configure Groq locally after a synthetic request, without printing the key."""

import getpass
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://api.groq.com/openai/v1"
MODEL = "openai/gpt-oss-120b"


def verify(key):
    conn = http.client.HTTPSConnection("api.groq.com", timeout=30)
    try:
        conn.request(
            "POST",
            "/openai/v1/chat/completions",
            json.dumps(
                {
                    "model": MODEL,
                    "messages": [{"role": "user", "content": "Reply only with OK."}],
                    "max_completion_tokens": 512,
                    "reasoning_effort": "low",
                }
            ),
            {"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            sys.exit(
                f"Groq: HTTP {response.status}. Проверьте ключ и доступ к модели. Настройки не изменены."
            )
        if not json.loads(response.read())["choices"][0]["message"]["content"].strip():
            sys.exit("Groq вернул пустой ответ. Настройки не изменены.")
    except (OSError, http.client.HTTPException, ValueError, LookupError, TypeError, AttributeError):
        sys.exit("Не удалось проверить ответ Groq. Настройки не изменены.")
    finally:
        conn.close()


def save(path, key):
    values = {"AI_BASE": BASE, "AI_MODEL": MODEL, "AI_KEY": key}
    lines = path.read_text().splitlines()
    keep = [
        line for line in lines if not re.match(r"^\s*(?:export\s+)?AI_(BASE|MODEL|KEY)\s*=", line)
    ]
    with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=".env.", delete=False) as tmp:
        tmp.write("\n".join(keep + [f"{k}={v}" for k, v in values.items()]) + "\n")
    os.replace(tmp.name, path)


def main():
    path = ROOT / ".env"
    if not path.is_file() or path.is_symlink():
        sys.exit("Сначала запустите python3 scripts/start.py")
    if any(k in os.environ for k in ("AI_KEY", "AI_MODEL", "AI_BASE")):
        sys.exit("Уберите AI_KEY, AI_MODEL и AI_BASE из окружения терминала: они перекрывают .env.")
    print(
        f"Проверка {MODEL} на Groq: один тестовый запрос без писем. После проверки заменю настройки AI в .env."
    )
    warnings.simplefilter("error", getpass.GetPassWarning)
    try:
        key = getpass.getpass("Ключ Groq (скрытый ввод): ").strip()
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
        sys.exit("Ввод отменён. Запустите команду в интерактивном терминале.")
    if not re.fullmatch(r"gsk_[a-zA-Z0-9_-]{20,200}", key):
        sys.exit("Проверьте формат ключа Groq.")
    verify(key)
    save(path, key)
    subprocess.run(
        ["docker", "compose", "up", "-d", "--no-deps", "--wait", "api"], cwd=ROOT, check=True
    )
    print("Groq подключён. Обновите OpenMail и выберите «С Groq» в чате.")


if __name__ == "__main__":
    main()
