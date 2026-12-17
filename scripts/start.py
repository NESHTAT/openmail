"""First run and subsequent starts from a clone or extracted release."""

import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]


def run(*args):
    return subprocess.run(args, cwd=root, check=True)


try:
    run("docker", "compose", "version")
    if not (root / ".env").exists():
        run(sys.executable, "scripts/configure.py")
    run("docker", "compose", "up", "-d", "--build", "--wait", "--wait-timeout", "180")
    address = subprocess.check_output(
        ["docker", "compose", "port", "api", "8000"], cwd=root, text=True
    ).strip()
    print(f"OpenMail: http://{address}/app")
    print(f"Регистрация: http://{address}/register")
except FileNotFoundError:
    sys.exit("Установите Docker с Compose v2 и запустите Docker.")
except subprocess.CalledProcessError:
    sys.exit("Не удалось запустить OpenMail. Проверьте Docker и вывод команды выше.")
