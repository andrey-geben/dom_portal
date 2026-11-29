"""Заявки жителей и сроки их исполнения."""
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import House, Person, Premise

# Нормативные сроки реакции по приоритету.
SLA = {
    "urgent": timedelta(hours=4),
    "high": timedelta(hours=24),
    "normal": timedelta(hours=72),
    "low": timedelta(days=7),
}


class Ticket(models.Model):
    """Заявка: протечка, лампа, лифт, кровля — всё, что требует реакции."""

    class Status(models.TextChoices):
        NEW = "new", "Новая"
        ACCEPTED = "accepted", "Принята"
        IN_PROGRESS = "in_progress", "В работе"
        DONE = "done", "Выполнена"
        REJECTED = "rejected", "Отклонена"

    class Priority(models.TextChoices):
        LOW = "low", "Низкий"
        NORMAL = "normal", "Обычный"
        HIGH = "high", "Высокий"
        URGENT = "urgent", "Аварийный"

    class Category(models.TextChoices):
        PLUMBING = "plumbing", "Сантехника"
        ELECTRIC = "electric", "Электрика"
        HEATING = "heating", "Отопление"
        LIFT = "lift", "Лифт"
        ROOF = "roof", "Кровля"
        FACADE = "facade", "Фасад"
        ENTRANCE = "entrance", "Подъезд"
        OTHER = "other", "Другое"

    number = models.CharField("номер", max_length=20, unique=True, null=True, blank=True)
    house = models.ForeignKey(House, on_delete=models.CASCADE, related_name="tickets", verbose_name="дом")
    premise = models.ForeignKey(
        Premise,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tickets",
        verbose_name="помещение",
        help_text="Пусто, если заявка по общей зоне",
    )
    author = models.ForeignKey(
        Person,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="tickets",
        verbose_name="автор",
    )
    category = models.CharField("категория", max_length=20, choices=Category.choices, default=Category.OTHER)
    title = models.CharField("тема", max_length=150)
    description = models.TextField("описание", blank=True)
    status = models.CharField("статус", max_length=20, choices=Status.choices, default=Status.NEW)
    priority = models.CharField("приоритет", max_length=20, choices=Priority.choices, default=Priority.NORMAL)
    assigned_to = models.CharField("исполнитель", max_length=120, blank=True)
    due_at = models.DateTimeField("срок", null=True, blank=True)
    resolution = models.TextField("что сделано", blank=True)
    created_at = models.DateTimeField("создана", auto_now_add=True)
    updated_at = models.DateTimeField("обновлена", auto_now=True)
    closed_at = models.DateTimeField("закрыта", null=True, blank=True)

    class Meta:
        verbose_name = "заявка"
        verbose_name_plural = "заявки"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "due_at"])]

    def __str__(self) -> str:
        return f"№{self.number or '—'} · {self.title}"

    @property
    def is_open(self) -> bool:
        return self.status not in (self.Status.DONE, self.Status.REJECTED)

    @property
    def is_overdue(self) -> bool:
        return bool(self.is_open and self.due_at and self.due_at < timezone.now())

    @property
    def status_slug(self) -> str:
        return self.status

    @property
    def status_css(self) -> str:
        return {
            self.Status.NEW: "chip-new",
            self.Status.ACCEPTED: "chip-work",
            self.Status.IN_PROGRESS: "chip-work",
            self.Status.DONE: "chip-done",
            self.Status.REJECTED: "chip-reject",
        }.get(self.status, "chip-new")

    def save(self, *args, **kwargs):
        if not self.due_at and self.status not in (self.Status.DONE, self.Status.REJECTED):
            self.due_at = timezone.now() + SLA.get(self.priority, SLA["normal"])

        super().save(*args, **kwargs)

        if not self.number:
            self.number = f"{self.created_at.year}-{self.pk:04d}"
            super().save(update_fields=["number"])


def ticket_photo_path(instance: "TicketPhoto", filename: str) -> str:
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    return f"tickets/{instance.ticket_id}/{uuid.uuid4().hex}.{extension}"


class TicketPhoto(models.Model):
    """Фотография к заявке: что было до и что стало после."""

    class Kind(models.TextChoices):
        BEFORE = "before", "До"
        AFTER = "after", "После"
        OTHER = "other", "Другое"

    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="photos", verbose_name="заявка")
    image = models.ImageField("фото", upload_to=ticket_photo_path)
    kind = models.CharField("вид", max_length=10, choices=Kind.choices, default=Kind.BEFORE)
    caption = models.CharField("подпись", max_length=120, blank=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ticket_photos",
        verbose_name="загрузил",
    )
    created_at = models.DateTimeField("загружено", auto_now_add=True)

    class Meta:
        verbose_name = "фото заявки"
        verbose_name_plural = "фото заявок"
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"{self.ticket.number} · {self.get_kind_display()}"
