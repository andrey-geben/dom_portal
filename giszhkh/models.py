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

    soap_action = models.CharField(
        "операция SOAP",
        max_length=80,
        default="getHouseList",
        help_text="Имя операции выгрузки домов по договору с ГИС ЖКХ.",
    )
    soap_namespace = models.CharField(
        "пространство имён SOAP",
        max_length=200,
        default="http://dom.gosuslugi.ru/ogkh/common/types",
    )

    mock_mode = models.BooleanField(
        "демо-режим обмена",
        default=True,
        help_text="Без реального шлюза: сообщения помечаются отправленными, запросы не уходят.",
    )
    auto_sync = models.BooleanField("синхронизировать дома автоматически", default=True)
    sync_interval_days = models.PositiveSmallIntegerField("интервал синхронизации, дней", default=30)

    last_sync_at = models.DateTimeField("последняя синхронизация", null=True, blank=True)
    last_sync_ok = models.BooleanField("синхронизация успешна", null=True, blank=True)
    last_sync_message = models.CharField("результат синхронизации", max_length=300, blank=True)
    synced_houses = models.PositiveIntegerField("загружено домов", default=0)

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

    @property
    def sync_due(self) -> bool:
        """Пора ли синхронизировать дома."""
        if not self.last_sync_at:
            return True
        from datetime import timedelta

        from django.utils import timezone

        return timezone.now() - self.last_sync_at >= timedelta(days=self.sync_interval_days)


class GisMessage(models.Model):
    """Очередь исходящих сообщений в ГИС ЖКХ."""

    class Kind(models.TextChoices):
        READING = "reading", "Показание"
        ACT = "act", "Акт выполненных работ"
        TICKET = "ticket", "Заявка"
        MEETING = "meeting", "ОСС: итоги голосования"

    class Status(models.TextChoices):
        PENDING = "pending", "В очереди"
        SENT = "sent", "Отправлено"
        ERROR = "error", "Ошибка"

    kind = models.CharField("тип", max_length=10, choices=Kind.choices)
    object_id = models.PositiveIntegerField("объект")
    payload = models.TextField("сообщение")
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField("попыток", default=0)
    last_error = models.CharField("ошибка", max_length=300, blank=True)
    created_at = models.DateTimeField("создано", auto_now_add=True)
    sent_at = models.DateTimeField("отправлено", null=True, blank=True)

    class Meta:
        verbose_name = "сообщение в ГИС ЖКХ"
        verbose_name_plural = "очередь ГИС ЖКХ"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "kind"])]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} #{self.object_id} · {self.get_status_display()}"


class GisExchangeLog(models.Model):
    """Журнал обмена с ГИС ЖКХ: запрос, ответ, время, ошибка."""

    created_at = models.DateTimeField("время", auto_now_add=True, db_index=True)
    message = models.ForeignKey(
        GisMessage, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="exchanges", verbose_name="сообщение",
    )
    endpoint = models.CharField("адрес шлюза", max_length=300, blank=True)
    request_body = models.TextField("запрос", blank=True)
    response_status = models.PositiveSmallIntegerField("код ответа", null=True, blank=True)
    response_body = models.TextField("ответ", blank=True)
    error = models.CharField("ошибка", max_length=300, blank=True)
    duration_ms = models.PositiveIntegerField("длительность, мс", default=0)
    ok = models.BooleanField("успешно", default=False)

    class Meta:
        verbose_name = "обмен с ГИС ЖКХ"
        verbose_name_plural = "журнал интеграции ГИС ЖКХ"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["-created_at", "ok"])]

    def __str__(self) -> str:
        return f"{self.created_at:%d.%m.%Y %H:%M} · {'OK' if self.ok else 'ошибка'}"
