"""Проверка эксплуатационной готовности портала."""
from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Проверяет настройки безопасности, базу и резервные копии перед запуском в эксплуатацию"

    def handle(self, *args, **options):
        checks = []
        db = settings.DATABASES["default"]["ENGINE"]
        backups_dir = Path(settings.BASE_DIR) / "backups"
        backups = sorted(backups_dir.glob("db-*")) if backups_dir.exists() else []

        checks.append(("DEBUG выключен", not settings.DEBUG, "DJANGO_DEBUG=0"))
        checks.append(("Секретный ключ не по умолчанию", "django-insecure" not in settings.SECRET_KEY, "задайте DJANGO_SECRET_KEY"))
        checks.append(("ALLOWED_HOSTS ограничен", "*" not in settings.ALLOWED_HOSTS, "DJANGO_ALLOWED_HOSTS=домен"))
        checks.append(("HTTPS-редирект", getattr(settings, "SECURE_SSL_REDIRECT", False), "DJANGO_SECURE=1 за прокси"))
        checks.append(("Cookie только по HTTPS", settings.SESSION_COOKIE_SECURE and settings.CSRF_COOKIE_SECURE, "DJANGO_SECURE=1"))
        checks.append(("HSTS", getattr(settings, "SECURE_HSTS_SECONDS", 0) > 0, "DJANGO_SECURE=1"))
        checks.append(("PostgreSQL", "postgresql" in db, "DATABASE_URL=postgres://..."))
        checks.append(("Резервные копии", bool(backups), "python manage.py backup_db"))
        checks.append(("Медиа отдаёт веб-сервер", not settings.DEBUG, "nginx /media/"))

        width = max(len(title) for title, _, _ in checks)
        for title, ok, hint in checks:
            mark = "OK " if ok else "!! "
            self.stdout.write(f"{mark}{title.ljust(width)}  {'' if ok else hint}")

        failed = sum(1 for _, ok, _ in checks if not ok)
        self.stdout.write("")
        if failed:
            self.stdout.write(self.style.WARNING(f"Замечаний: {failed} из {len(checks)}"))
        else:
            self.stdout.write(self.style.SUCCESS("Все проверки пройдены"))
