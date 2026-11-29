"""Аутентификация жителя по номеру телефона."""
from django.contrib.auth.backends import ModelBackend

from .models import Person, normalize_phone


class PhoneBackend(ModelBackend):
    """Вход по телефону: ищем человека, у которого есть учётная запись.

    Пароль необязателен: для жителей на первом этапе достаточно телефона.
    Перед продакшном здесь появится одноразовый код из Telegram или SMS.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        phone = kwargs.get("phone") or username
        if not phone:
            return None

        normalized = normalize_phone(phone)
        if not normalized:
            return None

        person = (
            Person.objects.select_related("user")
            .filter(phone_normalized=normalized, is_active=True, user__isnull=False)
            .first()
        )
        if person is None:
            return None

        user = person.user
        if password and not user.check_password(password):
            return None
        if not user.is_active:
            return None
        return user
