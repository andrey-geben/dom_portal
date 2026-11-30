"""Журналирование доступа к персональным данным."""
from __future__ import annotations

from .models import AuditEvent

PII_PREFIXES = (
    "/my/",
    "/desk/",
    "/admin/",
    "/acts/",
    "/tickets/",
    "/login/",
    "/register/",
)


def log(request, action: str, obj=None, note: str = "", object_type: str = "", object_id: str = "") -> AuditEvent:
    user = getattr(request, "user", None)
    return AuditEvent.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        object_type=object_type or (obj.__class__.__name__ if obj is not None else ""),
        object_id=str(object_id or (getattr(obj, "pk", "") if obj is not None else "")),
        object_repr=str(obj)[:200] if obj is not None else "",
        path=(request.path or "")[:300],
        method=(request.method or "")[:8],
        ip=(request.META.get("REMOTE_ADDR") or "")[:45],
        user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:300],
        note=note[:200],
    )
