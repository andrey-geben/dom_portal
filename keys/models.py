"""Реестр ключей от общего имущества МКД и журнал выдачи/возврата."""
from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import House, Person


class StoragePlace(models.Model):
    """Место хранения ключей: сейф, шкаф, помещение консьержа."""

    house = models.ForeignKey(House, on_delete=models.CASCADE, related_name="key_storages", verbose_name="дом")
    name = models.CharField("название", max_length=120)
    location = models.CharField("где находится", max_length=200, blank=True)
    responsible = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="key_storages", verbose_name="ответственный",
    )
    is_locked = models.BooleanField("запирается", default=True)
    notes = models.CharField("примечания", max_length=200, blank=True)

    class Meta:
        verbose_name = "место хранения ключей"
        verbose_name_plural = "места хранения ключей"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.house})"

    @property
    def keys_count(self) -> int:
        return self.keys.count()


class Key(models.Model):
    """Ключ от помещения или оборудования общего имущества."""

    class Kind(models.TextChoices):
        ENTRANCE = "entrance", "Подъезд"
        BASEMENT = "basement", "Подвал"
        ROOF = "roof", "Кровля / выход на крышу"
        ELECTRICAL = "electrical", "Электрощитовая"
        ELEVATOR = "elevator", "Лифтовая"
        ENGINEERING = "engineering", "Инженерные помещения"
        YARD = "yard", "Придомовая территория"
        OTHER = "other", "Прочее"

    class Status(models.TextChoices):
        STORAGE = "storage", "На хранении"
        ISSUED = "issued", "Выдан"
        LOST = "lost", "Утерян"
        WRITTEN_OFF = "written_off", "Списан"

    house = models.ForeignKey(House, on_delete=models.CASCADE, related_name="keys", verbose_name="дом")
    code = models.CharField(
        "номер / код ключа", max_length=40, help_text="Учётный номер по журналу, например К-01"
    )
    title = models.CharField("назначение", max_length=150, help_text="Например: подъезд 1, входная дверь")
    kind = models.CharField("вид", max_length=20, choices=Kind.choices, default=Kind.ENTRANCE)
    copies = models.PositiveSmallIntegerField("количество копий", default=1)
    storage_place = models.ForeignKey(
        StoragePlace, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="keys", verbose_name="место хранения",
    )
    responsible = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="keys_responsible", verbose_name="ответственный за хранение",
    )
    status = models.CharField("статус", max_length=12, choices=Status.choices, default=Status.STORAGE)
    comment = models.CharField("примечания", max_length=200, blank=True)
    created_at = models.DateTimeField("добавлен", auto_now_add=True)
    updated_at = models.DateTimeField("обновлён", auto_now=True)

    class Meta:
        verbose_name = "ключ"
        verbose_name_plural = "реестр ключей"
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["house", "code"], name="uniq_key_code_per_house")]

    def __str__(self) -> str:
        return f"{self.code} · {self.title}"

    @property
    def is_available(self) -> bool:
        return self.status == self.Status.STORAGE

    @property
    def current_issue(self):
        return self.issues.filter(returned_at__isnull=True).order_by("-issued_at").first()

    @property
    def has_overdue(self) -> bool:
        issue = self.current_issue
        return bool(issue and issue.is_overdue)


class KeyIssue(models.Model):
    """Запись журнала: выдача и возврат ключа."""

    key = models.ForeignKey(Key, on_delete=models.CASCADE, related_name="issues", verbose_name="ключ")
    issued_to = models.CharField("кому выдан (ФИО)", max_length=150)
    person = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="key_issues", verbose_name="карточка жителя",
    )
    organization = models.CharField("организация / подрядчик", max_length=150, blank=True)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="key_issues_issued", verbose_name="кто выдал",
    )
    issued_at = models.DateTimeField("выдан", default=timezone.now)
    planned_return_at = models.DateTimeField("плановый возврат", null=True, blank=True)
    returned_at = models.DateTimeField("возвращён", null=True, blank=True)
    returned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="key_issues_received", verbose_name="кто принял возврат",
    )
    purpose = models.CharField("цель выдачи", max_length=200, blank=True)
    comment = models.CharField("примечания", max_length=200, blank=True)

    class Meta:
        verbose_name = "запись журнала ключей"
        verbose_name_plural = "журнал ключей"
        ordering = ["-issued_at"]
        indexes = [models.Index(fields=["key", "-issued_at"])]

    def __str__(self) -> str:
        return f"{self.key.code} → {self.issued_to}"

    @property
    def is_open(self) -> bool:
        return self.returned_at is None

    @property
    def is_overdue(self) -> bool:
        return bool(
            self.is_open and self.planned_return_at and self.planned_return_at < timezone.now()
        )
