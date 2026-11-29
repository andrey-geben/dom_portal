"""Безопасная консоль админки: только разрешённые команды."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from django.conf import settings

from .models import CommandLog

BASE_DIR = Path(settings.BASE_DIR)

CONSOLE_COMMANDS = {
    "migrate": {
        "title": "Обновить структуру базы",
        "command": "python manage.py migrate",
        "risk": "Меняет схему базы данных. Перед запуском сделайте резервную копию.",
        "danger": True,
    },
    "createsuperuser": {
        "title": "Создать администратора",
        "command": "python manage.py createsuperuser",
        "risk": "Создаёт учётную запись с полными правами. Пароль показывается один раз.",
        "danger": True,
        "fields": ("username", "email", "password"),
    },
    "seed_demo": {
        "title": "Демо-данные дома Садовая, 52",
        "command": "python manage.py seed_demo",
        "risk": "Добавляет демонстрационные данные в текущую базу. Не запускайте на рабочих данных.",
        "danger": True,
    },
    "send_verification_reminders": {
        "title": "Напоминания о поверке приборов",
        "command": "python manage.py send_verification_reminders",
        "risk": "Отправляет письма собственникам. Повторный запуск не дублирует отправленные.",
        "danger": False,
    },
    "send_inspection_reminders": {
        "title": "Напоминания об осмотрах",
        "command": "python manage.py send_inspection_reminders --days 30",
        "risk": "Отправляет письма сотрудникам. Не чаще одного раза в 7 дней на осмотр.",
        "danger": False,
        "fields": ("days",),
    },
}


def run_command(name: str, user, data: dict | None = None) -> CommandLog:
    """Выполнить разрешённую команду и записать результат в журнал."""
    spec = CONSOLE_COMMANDS.get(name)
    if spec is None:
        raise ValueError("Команда не разрешена.")

    data = data or {}
    argv = [sys.executable, "manage.py", name]
    env = os.environ.copy()
    env.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

    if name == "createsuperuser":
        env["DJANGO_SUPERUSER_USERNAME"] = data.get("username", "")
        env["DJANGO_SUPERUSER_EMAIL"] = data.get("email", "")
        env["DJANGO_SUPERUSER_PASSWORD"] = data.get("password", "")
        argv.append("--noinput")
    elif name == "send_inspection_reminders":
        days = str(data.get("days") or "30")
        argv += ["--days", days]

    started = time.monotonic()
    try:
        process = subprocess.run(
            argv,
            cwd=BASE_DIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=600,
        )
        output = (process.stdout or "") + (process.stderr or "")
        ok = process.returncode == 0
    except subprocess.TimeoutExpired:
        output = "Команда не завершилась за 10 минут и была остановлена."
        ok = False
    except OSError as exc:
        output = f"Не удалось запустить команду: {exc}"
        ok = False

    duration_ms = int((time.monotonic() - started) * 1000)
    return CommandLog.objects.create(
        command=name,
        command_line=spec["command"],
        user=user if getattr(user, "is_authenticated", False) else None,
        duration_ms=duration_ms,
        ok=ok,
        output=output[-8000:],
    )
