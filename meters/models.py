"""Приборы учёта и показания."""
import calendar
import uuid
from datetime import date, timedelta

from django.db import models

from core.models import House, Premise


def add_months(source: date, months: int) -> date:
    """Прибавить месяцы к дате, не выходя за границы месяца."""
    year = source.year + (source.month - 1 + months) // 12
    month = (source.month - 1 + months) % 12 + 1
    day = min(source.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def meter_photo_path(instance: "Meter", filename: str) -> str:
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    return f"meters/{instance.premise_id}/{uuid.uuid4().hex}.{suffix}"


def meter_document_path(instance: "MeterDocument", filename: str) -> str:
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    return f"meters/documents/{uuid.uuid4().hex}.{suffix}"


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

    class Review(models.TextChoices):
        PENDING = "pending", "На проверке"
        APPROVED = "approved", "Принят"
        REJECTED = "rejected", "Отклонён"

    premise = models.ForeignKey(
        Premise,
        on_delete=models.CASCADE,
        related_name="meters",
        verbose_name="помещение",
        null=True,
        blank=True,
        help_text="Пусто для общедомового прибора учёта.",
    )
    house = models.ForeignKey(
        House,
        on_delete=models.CASCADE,
        related_name="common_meters",
        verbose_name="дом (для ОДПУ)",
        null=True,
        blank=True,
    )
    kind = models.CharField("тип", max_length=20, choices=Kind.choices)
    serial = models.CharField("заводской номер", max_length=50, unique=True)
    model_name = models.CharField("модель", max_length=120, blank=True)
    installed_on = models.DateField("дата установки", null=True, blank=True)
    verified_on = models.DateField("последняя поверка", null=True, blank=True)
    mpi_months = models.PositiveSmallIntegerField("межповерочный интервал, мес.", default=72)
    location = models.CharField("место установки", max_length=120, blank=True)
    status = models.CharField("статус", max_length=20, choices=Status.choices, default=Status.ACTIVE)

    review_status = models.CharField("проверка", max_length=10, choices=Review.choices, default=Review.APPROVED)
    is_two_tariff = models.BooleanField(
        "два тарифа (Т1/Т2)",
        default=False,
        help_text="Для электроэнергии: показания подаются отдельно по дню и ночи.",
    )
    submitted_by = models.ForeignKey(
        "core.Person",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_meters",
        verbose_name="заявил",
    )
    submitted_at = models.DateTimeField("заявлен", null=True, blank=True)
    is_late = models.BooleanField(
        "подано после срока", default=False,
        help_text="Показание принято после установленной даты приёма — передаётся с пометкой.",
    )
    photo = models.ImageField("фото прибора", upload_to=meter_photo_path, blank=True)
    reject_reason = models.CharField("причина отклонения", max_length=200, blank=True)

    class Meta:
        verbose_name = "прибор учёта"
        verbose_name_plural = "приборы учёта"
        ordering = ["premise__number", "kind"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} · {self.serial}"

    @property
    def is_common(self) -> bool:
        """Общедомовой прибор учёта (ОДПУ)."""
        return self.premise_id is None

    def save(self, *args, **kwargs):
        if self.premise_id and not self.house_id:
            self.house_id = self.premise.house_id
        super().save(*args, **kwargs)

    def clean(self):
        from django.core.exceptions import ValidationError

        if bool(self.premise_id) == bool(self.house_id):
            raise ValidationError("Укажите либо помещение, либо дом для ОДПУ — что-то одно.")

    @property
    def is_approved(self) -> bool:
        return self.review_status == self.Review.APPROVED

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


class MeterDocument(models.Model):
    """Документ по прибору: паспорт, свидетельство о поверке, акт."""

    class Kind(models.TextChoices):
        PASSPORT = "passport", "Паспорт прибора"
        VERIFICATION = "verification", "Свидетельство о поверке"
        ACT = "act", "Акт ввода в эксплуатацию"
        OTHER = "other", "Другое"

    meter = models.ForeignKey(Meter, on_delete=models.CASCADE, related_name="documents", verbose_name="прибор")
    kind = models.CharField("вид", max_length=20, choices=Kind.choices, default=Kind.OTHER)
    title = models.CharField("название", max_length=200, blank=True)
    file = models.FileField("файл", upload_to=meter_document_path)
    uploaded_by = models.ForeignKey(
        "core.Person",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="meter_documents",
        verbose_name="загрузил",
    )
    uploaded_at = models.DateTimeField("загружен", auto_now_add=True)

    class Meta:
        verbose_name = "документ прибора"
        verbose_name_plural = "документы приборов"
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return self.title or self.file.name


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

    class Tariff(models.TextChoices):
        SINGLE = "", "Однотарифный"
        T1 = "t1", "Т1 · день"
        T2 = "t2", "Т2 · ночь"

    meter = models.ForeignKey(Meter, on_delete=models.CASCADE, related_name="readings", verbose_name="прибор")
    period = models.DateField("период", help_text="первое число расчётного месяца")
    tariff = models.CharField(
        "тариф", max_length=4, choices=Tariff.choices, blank=True, default=""
    )
    value = models.DecimalField("показание", max_digits=12, decimal_places=3)
    is_late = models.BooleanField(
        "подано после срока", default=False,
        help_text="Показание принято после установленной даты приёма — передаётся с пометкой.",
    )
    photo = models.ImageField(
        "фото счётчика",
        upload_to="readings/%Y/%m/",
        blank=True,
        help_text="Снимок табло, сделанный жителем при подаче показания.",
    )
    source = models.CharField("источник", max_length=20, choices=Source.choices, default=Source.ADMIN)
    status = models.CharField("статус", max_length=20, choices=Status.choices, default=Status.DRAFT)
    taken_at = models.DateTimeField("передано", auto_now_add=True)
    comment = models.CharField("комментарий", max_length=200, blank=True)

    class Meta:
        verbose_name = "показание"
        verbose_name_plural = "показания"
        ordering = ["-period", "meter__premise__number"]
        constraints = [
            models.UniqueConstraint(
                fields=["meter", "period", "tariff"], name="uniq_reading_per_meter_period_tariff"
            ),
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
