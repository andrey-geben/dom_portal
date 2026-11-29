"""SSO-cookie общего контура VHS."""
from django.conf import settings


def set_vhs_sso(response, username: str, role: str = "admin", secret: str | None = None):
    """Выставить vhs_sso, чтобы VHS-Security открывался без повторного входа."""
    secret = (secret or getattr(settings, "VHS_SSO_SECRET", "") or "").strip()
    if not secret or not username:
        return response

    from itsdangerous import URLSafeTimedSerializer

    token = URLSafeTimedSerializer(secret, salt="vhs-sso").dumps({"username": username, "role": role})
    response.set_cookie(
        "vhs_sso",
        token,
        max_age=7 * 24 * 3600,
        httponly=True,
        samesite="Lax",
        path="/",
    )
    return response
