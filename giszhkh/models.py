"""Настройки обмена с ГИС ЖКХ по SOAP."""
from django.db import models


DEFAULT_ENDPOINTS = {
    "test": "https://dom-test.gosuslugi.ru/ext-bus-common-service/services/CommonService",
    "prod": "https://dom.gosuslugi.ru/ext-bus-common-service/services/CommonService",
}


class GisSettings(models.Model):
    """Параметры подключения к SOAP-сервисам ГИС ЖКХ."""

    class Environment(models.TextChoices):
        TEST = "test", "Тестовый контур"
        PROD = "prod", "Продуктивный контур"

    is_enabled = models.BooleanField("интеграция включена", default=False)
    environment = models.CharField(
        "контур", max_length=10, choices=Environment.choices, default=Environment.TEST
    )
    endpoint_url = models.URLField(
        "адрес SOAP-сервиса",
        blank=True,
        help_text="Оставьте пустым, чтобы использовать адрес контура по умолчанию.",
    )
    org_guid = models.CharField(
        "идентификатор организации (orgPPAGUID)",
        max_length=60,
        blank=True,
        help_text="GUID организации в ГИС ЖКХ.",
    )
    login = models.CharField("логин", max_length=120, blank=True)
    password = models.CharField("пароль", max_length=200, blank=True)
    certificate = models.FileField(
        "сертификат клиента",
        upload_to="gis/certs/",
        blank=True,
        help_text="PFX-файл с закрытым ключом для ГОСТ-TLS.",
    )
    certificate_password = models.CharField("пароль сертификата", max_length=200, blank=True)
    timeout_seconds = models.PositiveSmallIntegerField("таймаут, сек", default=30)

    last_check_at = models.DateTimeField("последняя проверка", null=True, blank=True)
    last_check_ok = models.BooleanField("проверка успешна", null=True, blank=True)
    last_check_message = models.CharField("результат проверки", max_length=300, blank=True)

    class Meta:
        verbose_name = "настройки ГИС ЖКХ"
        verbose_name_plural = "настройки ГИС ЖКХ"

    def __str__(self) -> str:
        return "Настройки ГИС ЖКХ"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get(cls) -> "GisSettings":
        settings_obj, _ = cls.objects.get_or_create(pk=1)
        return settings_obj

    @property
    def effective_endpoint(self) -> str:
        return self.endpoint_url or DEFAULT_ENDPOINTS.get(self.environment, "")

    @property
    def is_configured(self) -> bool:
        return bool(self.is_enabled and self.org_guid and self.effective_endpoint)
