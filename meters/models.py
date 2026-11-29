"""Приборы учёта и показания."""
import calendar
from datetime import date, timedelta

from django.db import models

from core.models import Premise


def add_months(source: date, months: int) -> date:
    """Прибавить месяцы к дате, не выходя за границы месяца."""
    year = source.year + (source.month - 1 + months) // 12
    month = (source.month - 1 + months) % 12 + 1
    day = min(source.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


class Meter(models.Model):
    """Индивидуальный прибор учёта."""

    class Kind(models.TextChoices):
        COLD_WATER = "hvs", "ХВС"
        HOT_WATER = "gvs", "ГВС"
        ELECTRICITY = "electric", "Электроэнергия"
        HEAT = "heat", "Отопление"

    class Status(models.TextChoices):
        ACTIVE = "active", "В работе"
        REPLACED = "replaced", "Заменён"
        CHECKING = "checking", "На поверке"

    premise = models.ForeignKey(Premise, on_delete=models.CASCADE, related_name="meters", verbose_name="помещение")
    kind = models.CharField("тип", max_length=20, choices=Kind.choices)
    serial = models.CharField("заводской номер", max_length=50, unique=True)
    model_name = models.CharField("модель", max_length=120, blank=True)
    installed_on = models.DateField("дата установки", null=True, blank=True)
    verified_on = models.DateField("последняя поверка", null=True, blank=True)
    mpi_months = models.PositiveSmallIntegerField("межповерочный интервал, мес.", default=72)
    location = models.CharField("место установки", max_length=120, blank=True)
    status = models.CharField("статус", max_length=20, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        verbose_name = "прибор учёта"
        verbose_name_plural = "приборы учёта"
        ordering = ["premise__number", "kind"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} · {self.serial}"

    @property
    def next_verification(self) -> date | None:
        if not self.verified_on:
            return None
        return add_months(self.verified_on, self.mpi_months)

    @property
    def verification_state(self) -> str:
        nxt = self.next_verification
        if not nxt:
            return "none"
        today = date.today()
        if nxt < today:
            return "expired"
        if nxt <= today + timedelta(days=60):
            return "due"
        return "ok"

    @property
    def verification_label(self) -> str:
        return {
            "none": "не задана",
            "expired": "просрочена",
            "due": "истекает",
            "ok": "в порядке",
        }[self.verification_state]

    @property
    def days_to_verification(self) -> int | None:
        nxt = self.next_verification
        if not nxt:
            return None
        return (nxt - date.today()).days


class Reading(models.Model):
    """Показание прибора за расчётный период."""

    class Source(models.TextChoices):
        RESIDENT = "resident", "Житель"
        ADMIN = "admin", "Администратор"
        BOT = "bot", "Telegram-бот"
        OCR = "ocr", "Распознавание фото"

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        CONFIRMED = "confirmed", "Принято"
        REJECTED = "rejected", "Отклонено"

    meter = models.ForeignKey(Meter, on_delete=models.CASCADE, related_name="readings", verbose_name="прибор")
    period = models.DateField("период", help_text="первое число расчётного месяца")
    value = models.DecimalField("показание", max_digits=12, decimal_places=3)
    source = models.CharField("источник", max_length=20, choices=Source.choices, default=Source.ADMIN)
    status = models.CharField("статус", max_length=20, choices=Status.choices, default=Status.DRAFT)
    taken_at = models.DateTimeField("передано", auto_now_add=True)
    comment = models.CharField("комментарий", max_length=200, blank=True)

    class Meta:
        verbose_name = "показание"
        verbose_name_plural = "показания"
        ordering = ["-period", "meter__premise__number"]
        constraints = [
            models.UniqueConstraint(fields=["meter", "period"], name="uniq_reading_per_meter_period"),
        ]

    def __str__(self) -> str:
        return f"{self.meter} — {self.period:%m.%Y}: {self.value}"


class VerificationNotice(models.Model):
    """Отправленное напоминание о поверке — защита от дублей."""

    class Kind(models.TextChoices):
        DUE_60 = "due_60", "За 60 дней"
        DUE_30 = "due_30", "За 30 дней"
        EXPIRED = "expired", "Просрочена"

    meter = models.ForeignKey(Meter, on_delete=models.CASCADE, related_name="notices", verbose_name="прибор")
    kind = models.CharField("вид", max_length=20, choices=Kind.choices)
    verification_date = models.DateField("дата поверки")
    channel = models.CharField("канал", max_length=20, default="console")
    recipient = models.ForeignKey(
        "core.Person",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verification_notices",
        verbose_name="получатель",
    )
    sent_at = models.DateTimeField("отправлено", auto_now_add=True)

    class Meta:
        verbose_name = "напоминание о поверке"
        verbose_name_plural = "напоминания о поверке"
        ordering = ["-sent_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["meter", "kind", "verification_date"],
                name="uniq_notice_per_meter_kind_date",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.meter} · {self.get_kind_display()} · {self.verification_date:%d.%m.%Y}"
