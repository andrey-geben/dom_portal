# -*- coding: utf-8 -*-
"""Снимок страницы поверок: рендер через тестовый клиент + встроенный CSS."""
import os
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.test import Client  # noqa: E402

settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["testserver"]

User = get_user_model()
staff, _ = User.objects.get_or_create(username="preview_staff", defaults={"is_staff": True})
staff.is_staff = True
staff.first_name = "Правление ТСЖ"
staff.save()

client = Client()
client.force_login(staff)
response = client.get("/verification/")

html = response.content.decode("utf-8")
css = Path("static/css/app.css").read_text(encoding="utf-8")
html = html.replace('<link rel="stylesheet" href="/static/css/app.css">', f"<style>{css}</style>")

out = Path(r"C:\Users\user\Documents\deepseek-harness\default-workspace\img\preview_verification.html")
out.write_text(html, encoding="utf-8")
print("status:", response.status_code, "bytes:", len(html))

staff.delete()
