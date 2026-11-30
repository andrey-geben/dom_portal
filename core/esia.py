"""Интеграция с ЕСИА: авторизация и привязка учётной записи."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
from urllib.parse import urlencode

import requests
from django.core.signing import TimestampSigner, BadSignature


class EsiaError(Exception):
    """Ошибка взаимодействия с ЕСИА."""


def _signer() -> TimestampSigner:
    return TimestampSigner(salt="esia")


def make_state() -> str:
    return _signer().sign(secrets.token_urlsafe(16))


def check_state(state: str) -> bool:
    try:
        _signer().unsign(state, max_age=600)
        return True
    except BadSignature:
        return False


def authorize_url(settings_obj, state: str) -> str:
    params = {
        "client_id": settings_obj.client_id,
        "response_type": "code",
        "redirect_uri": settings_obj.redirect_uri,
        "scope": settings_obj.scope or "openid",
        "state": state,
    }
    return f"{settings_obj.authorize_url}?{urlencode(params)}"


def exchange_code(settings_obj, code: str) -> dict:
    """Обменять код авторизации на токен и получить профиль (реальный режим)."""
    credentials = base64.b64encode(
        f"{settings_obj.client_id}:{settings_obj.client_secret}".encode()
    ).decode()

    try:
        token_response = requests.post(
            settings_obj.token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings_obj.redirect_uri,
                "client_id": settings_obj.client_id,
            },
            headers={
                "Authorization": f"Basic {credentials}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            timeout=15,
        )
    except requests.RequestException as exc:
        raise EsiaError(f"Сервис ЕСИА недоступен: {exc}") from exc

    if token_response.status_code != 200:
        raise EsiaError(f"ЕСИА вернула {token_response.status_code} при обмене кода.")

    access_token = token_response.json().get("access_token")
    if not access_token:
        raise EsiaError("ЕСИА не вернула токен доступа.")

    try:
        profile_response = requests.get(
            settings_obj.userinfo_url,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        profile = profile_response.json() if profile_response.ok else {}
    except (requests.RequestException, ValueError):
        profile = {}

    return {
        "access_token": access_token,
        "esia_id": str(profile.get("snils") or profile.get("sub") or ""),
        "full_name": " ".join(
            part for part in (
                profile.get("lastName"), profile.get("firstName"), profile.get("middleName"),
            ) if part
        ),
        "email": profile.get("email") or "",
        "profile": profile,
    }


def mock_profile(esia_id: str) -> dict:
    """Демо-профиль для режима без реальных ключей."""
    if not esia_id:
        raise EsiaError("Укажите идентификатор ЕСИА (СНИЛС) для демо-входа.")
    return {
        "access_token": "demo",
        "esia_id": esia_id,
        "full_name": "",
        "email": "",
        "profile": {},
    }


def profile_hash(profile: dict) -> str:
    payload = json.dumps(profile, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
