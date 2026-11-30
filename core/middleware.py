"""Middleware аудита доступа к персональным данным."""
from __future__ import annotations

from .audit import PII_PREFIXES, log


class AuditMiddleware:
    """Пишет событие доступа для авторизованных пользователей на ПДн-маршрутах."""

    SKIP_SUFFIXES = (".css", ".js", ".png", ".jpg", ".svg", ".ico", ".woff", ".woff2", ".map")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        path = request.path or "/"
        user = getattr(request, "user", None)
        if not getattr(user, "is_authenticated", False):
            return response
        if path.startswith("/static/") or path.endswith(self.SKIP_SUFFIXES):
            return response
        if not any(path.startswith(prefix) for prefix in PII_PREFIXES):
            return response

        action = "login" if path.startswith("/login") else ("view" if request.method == "GET" else "update")
        try:
            log(request, action, object_type="route", object_id=path, note=f"HTTP {response.status_code}")
        except Exception:
            # аудит не должен ломать ответ пользователю
            pass
        return response
