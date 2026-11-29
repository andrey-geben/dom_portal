# -*- coding: utf-8 -*-
"""Проверка WHEP-плеера через origin портала (CORS)."""
import os
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ["VHS_STREAMER_URL"] = "http://127.0.0.1:8100"
os.environ["VHS_API_KEY"] = "gucfiK2Ez_bykJJiLd8oFqrObkbJ8T8dxp9iuuD2nmg"

import django  # noqa: E402

django.setup()

from video.vhs import fetch_streams  # noqa: E402

stream = fetch_streams()[0]
url = stream["webrtc_url"]
name = stream["camera_name"]
print("stream:", url)

CSS = Path("static/css/app.css").read_text(encoding="utf-8")
MODAL = Path("templates/video/_camera_modal.html").read_text(encoding="utf-8")

html = f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><style>{CSS}</style></head>
<body class="modal-open">
<button id="probe" data-camera-url="{url}" data-camera-name="{name}" style="display:none">probe</button>
{MODAL}
<script>window.addEventListener("load", function () {{ document.getElementById("probe").click(); }});</script>
</body></html>"""

Path("static/preview_modal.html").write_text(html, encoding="utf-8")
print("written to static/preview_modal.html", len(html))
