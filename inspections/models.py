"""Осмотры конструктивных элементов и выявленные дефекты."""
from datetime import date

from django.db import models

from core.models import House, Premise


class Element(models.TextChoices):
    ROOF = "roof", "Кровля"
    FACADE = "facade", "Фасад"
    BASEMENT = "basement", "Подвал"
    STAIRS = "stairs", "Лестницы"
    WINDOWS = "windows", "Окна и двери МОП"
    ENGINEERING = "engineering", "Инженерные системы"
    YARD = "yard", "Придомовая территория"


class Inspection(models.Model):
    """Плановый или внеплановый осмотр дома."""

    class Kind(models.TextChoices):
        SPRING = "spring", "Весенний общий"
        AUTUMN = "autumn", "Осенний общий"
        PARTIAL = "partial", "Частичный"
        UNSCHEDULED = "unscheduled", "Внеплановый"

    class Status(models.TextChoices):
        PLANNED = "planned", "Запланирован"
        IN_PROGRESS = "in_progress", "Идёт"
        DONE = "done", "Завершён"

    house = models.ForeignKey(House, on_delete=models.CASCADE, related_name="inspections", verbose_name="дом")
    kind = models.CharField("вид", max_length=20, choices=Kind.choices, default=Kind.PARTIAL)
    status = models.CharField("статус", max_length=20, choices=Status.choices, default=Status.PLANNED)
    planned_date = models.DateField("плановая дата", default=date.today)
    fact_date = models.DateField("фактическая дата", null=True, blank=True)
    inspector = models.CharField("кто проводил", max_length=120, blank=True)
    notes = models.TextField("примечания", blank=True)
    reminded_at = models.DateTimeField("напоминание отправлено", null=True, blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        verbose_name = "осмотр"
        verbose_name_plural = "осмотры"
        ordering = ["-planned_date"]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} · {self.planned_date:%d.%m.%Y}"

    @property
    def is_overdue(self) -> bool:
        return self.status != self.Status.DONE and self.planned_date < date.today()

    @property
    def progress(self) -> dict:
        items = self.items.all()
        total = items.count()
        checked = items.exclude(result=InspectionItem.Result.PENDING).count()
        return {
            "total": total,
            "checked": checked,
            "percent": round(checked / total * 100) if total else 0,
        }


class InspectionItem(models.Model):
    """Пункт чек-листа внутри осмотра."""

    class Result(models.TextChoices):
        PENDING = "pending", "Не проверено"
        OK = "ok", "Норма"
        DEFECT = "defect", "Дефект"
        NA = "na", "Не применимо"

    inspection = models.ForeignKey(
        Inspection, on_delete=models.CASCADE, related_name="items", verbose_name="осмотр"
    )
    element = models.CharField("элемент", max_length=20, choices=Element.choices)
    question = models.CharField("пункт", max_length=200)
    result = models.CharField("результат", max_length=10, choices=Result.choices, default=Result.PENDING)
    comment = models.CharField("комментарий", max_length=200, blank=True)
    order = models.PositiveSmallIntegerField("порядок", default=0)

    class Meta:
        verbose_name = "пункт осмотра"
        verbose_name_plural = "пункты осмотра"
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"{self.get_element_display()}: {self.question}"


class Defect(models.Model):
    """Дефект: выявлен → предъявлен УК → устранён → проверен."""

    class Status(models.TextChoices):
        FOUND = "found", "Выявлен"
        CLAIMED = "claimed", "Предъявлен УК"
        FIXED = "fixed", "Устранён"
        VERIFIED = "verified", "Проверен"

    class Severity(models.TextChoices):
        LOW = "low", "Низкая"
        MEDIUM = "medium", "Средняя"
        HIGH = "high", "Высокая"
        CRITICAL = "critical", "Критическая"

    house = models.ForeignKey(House, on_delete=models.CASCADE, related_name="defects", verbose_name="дом")
    inspection = models.ForeignKey(
        Inspection,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="defects",
        verbose_name="осмотр",
    )
    premise = models.ForeignKey(
        Premise,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="defects",
        verbose_name="помещение",
    )
    element = models.CharField("элемент", max_length=20, choices=Element.choices)
    title = models.CharField("что выявлено", max_length=150)
    description = models.TextField("описание", blank=True)
    severity = models.CharField("критичность", max_length=10, choices=Severity.choices, default=Severity.MEDIUM)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.FOUND)
    contractor = models.CharField("подрядчик", max_length=120, blank=True)
    found_at = models.DateField("выявлен", default=date.today)
    claimed_at = models.DateField("предъявлен", null=True, blank=True)
    fixed_at = models.DateField("устранён", null=True, blank=True)
    verified_at = models.DateField("проверен", null=True, blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        verbose_name = "дефект"
        verbose_name_plural = "дефекты"
        ordering = ["-found_at", "-id"]
        indexes = [models.Index(fields=["status", "severity"])]

    def __str__(self) -> str:
        return f"{self.title} ({self.get_element_display()})"

    @property
    def is_open(self) -> bool:
        return self.status in (self.Status.FOUND, self.Status.CLAIMED)
