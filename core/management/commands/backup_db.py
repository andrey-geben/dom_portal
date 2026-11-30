"""Резервное копирование базы данных с ротацией."""
from __future__ import annotations

import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Создаёт резервную копию базы (SQLite-копия или pg_dump) и чистит старые"

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=14, help="Сколько копий хранить")
        parser.add_argument("--dir", default="", help="Каталог для копий (по умолчанию backups/)")

    def handle(self, *args, **options):
        keep = max(1, options["keep"])
        target_dir = Path(options["dir"]) if options["dir"] else Path(settings.BASE_DIR) / "backups"
        target_dir.mkdir(parents=True, exist_ok=True)

        db = settings.DATABASES["default"]
        engine = db["ENGINE"]
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

        if engine.endswith("sqlite3"):
            source = Path(db["NAME"])
            if not source.exists():
                self.stderr.write("Файл базы не найден.")
                return
            target = target_dir / f"db-{stamp}.sqlite3"
            shutil.copy2(source, target)
        elif "postgresql" in engine:
            target = target_dir / f"db-{stamp}.dump"
            command = [
                "pg_dump",
                "--format=custom",
                "--no-owner",
                "--file", str(target),
                "--host", db.get("HOST") or "localhost",
                "--port", str(db.get("PORT") or 5432),
                "--username", db.get("USER") or "postgres",
                db.get("NAME") or "postgres",
            ]
            env = {}
            if db.get("PASSWORD"):
                env["PGPASSWORD"] = db["PASSWORD"]
            result = subprocess.run(command, capture_output=True, text=True, env={**__import__("os").environ, **env})
            if result.returncode != 0:
                self.stderr.write(f"pg_dump завершился с ошибкой: {result.stderr[:300]}")
                return
        else:
            self.stderr.write(f"Резервное копирование для {engine} не поддерживается.")
            return

        size_kb = target.stat().st_size / 1024
        self.stdout.write(self.style.SUCCESS(f"Копия создана: {target} ({size_kb:.0f} КБ)"))

        backups = sorted(target_dir.glob("db-*"), key=lambda item: item.stat().st_mtime, reverse=True)
        for old in backups[keep:]:
            old.unlink(missing_ok=True)
        self.stdout.write(f"Хранится копий: {min(len(backups), keep)} из {len(backups)}")
