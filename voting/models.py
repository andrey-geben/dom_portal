"""Электронное голосование на общем собрании собственников (ОСС)."""
from __future__ import annotations

import hashlib
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import House, Person


class Meeting(models.Model):
    """Общее собрание собственников."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        OPEN = "open", "Идёт голосование"
        CLOSED = "closed", "Завершено"

    class Source(models.TextChoices):
        PORTAL = "portal", "Создано в портале"
        GIS = "gis", "Импортировано из ГИС ЖКХ"

    class Platform(models.TextChoices):
        MAX = "max", "МАКС"
        TELEMOST = "telemost", "Яндекс.Телемост"
        ZOOM = "zoom", "Zoom"
        OTHER = "other", "Другая платформа"

    class Form(models.TextChoices):
        IN_PERSON = "in_person", "Очное"
        ABSENTEE = "absentee", "Заочное"
        MIXED = "mixed", "Очно-заочное"
        VIDEO = "video", "Видеоконференция"

    house = models.ForeignKey(House, on_delete=models.CASCADE, related_name="meetings", verbose_name="дом")
    source = models.CharField("источник", max_length=10, choices=Source.choices, default=Source.PORTAL)
    external_id = models.CharField(
        "идентификатор в ГИС ЖКХ", max_length=100, blank=True, db_index=True,
        help_text="Если собрание объявлено в ГИС ЖКХ, здесь хранится его номер.",
    )
    imported_at = models.DateTimeField("импортировано", null=True, blank=True)
    dedup_key = models.CharField(
        "ключ дедупликации", max_length=40, blank=True, null=True, unique=True,
        help_text="Отпечаток собрания: дом, тема, дата начала, форма. Защищает от повторного импорта.",
    )
    exported_at = models.DateTimeField("выгружено в ГИС", null=True, blank=True)
    export_status = models.CharField(
        "статус выгрузки", max_length=10,
        choices=[("pending", "Не выгружено"), ("sent", "Выгружено"), ("error", "Ошибка")],
        default="pending",
    )
    external_results = models.JSONField("итоги из ГИС", default=dict, blank=True)
    title = models.CharField("тема собрания", max_length=200)
    form = models.CharField("форма", max_length=10, choices=Form.choices, default=Form.ABSENTEE)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.DRAFT)

    initiator = models.CharField("инициатор", max_length=200, blank=True)
    opens_at = models.DateTimeField("начало голосования", null=True, blank=True)
    closes_at = models.DateTimeField("окончание голосования", null=True, blank=True)

    platform = models.CharField(
        "платформа видеосвязи", max_length=10, choices=Platform.choices, default=Platform.MAX,
        help_text="МАКС — основной вариант; для другой платформы укажите название и ссылку.",
    )
    platform_name = models.CharField(
        "название другой платформы", max_length=60, blank=True,
        help_text="Заполняется, если выбрана «Другая платформа».",
    )
    video_url = models.URLField(
        "ссылка на видеоконференцию", max_length=300, blank=True,
        help_text="Например, ссылка на комнату в МАКС, Яндекс.Телемост или Zoom.",
    )
    video_note = models.CharField("как подключиться", max_length=200, blank=True)
    video_code = models.CharField(
        "код конференции", max_length=8, blank=True,
        help_text="Короткий код, который ведущий называет участникам. Нужен для строгой отметки участия.",
    )
    protocol_number = models.CharField("номер протокола", max_length=40, blank=True)
    protocol_date = models.DateField("дата протокола", null=True, blank=True)
    decision_note = models.TextField("итоговое решение", blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="meetings_created", verbose_name="создал",
    )
    created_at = models.DateTimeField("создано", auto_now_add=True)
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    class Meta:
        verbose_name = "собрание (ОСС)"
        verbose_name_plural = "собрания (ОСС)"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} · {self.house}"

    @property
    def is_open(self) -> bool:
        if self.status != self.Status.OPEN:
            return False
        now = timezone.now()
        if self.opens_at and now < self.opens_at:
            return False
        if self.closes_at and now > self.closes_at:
            return False
        return True

    @property
    def total_area(self) -> Decimal:
        from core.models import Ownership

        rows = Ownership.objects.filter(
            premise__house=self.house, is_owner=True
        ).values_list("premise__area", flat=True)
        return sum((row or Decimal("0") for row in rows), Decimal("0"))

    def eligible_owners(self):
        """Собственники с правом голоса: карточка, площадь, доля."""
        from core.models import Ownership

        result: dict[int, dict] = {}
        rows = (
            Ownership.objects.filter(premise__house=self.house, is_owner=True)
            .select_related("person", "premise")
        )
        for ownership in rows:
            person = ownership.person
            if not person.is_active:
                continue
            item = result.setdefault(
                person.pk,
                {"person": person, "area": Decimal("0"), "premises": []},
            )
            area = (ownership.premise.area or Decimal("0")) * (ownership.share or Decimal("1"))
            item["area"] += area
            item["premises"].append(ownership.premise.number)
        return list(result.values())

    def total_weight(self) -> Decimal:
        return sum((item["area"] for item in self.eligible_owners()), Decimal("0"))


class AgendaItem(models.Model):
    """Вопрос повестки."""

    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="items", verbose_name="собрание")
    order = models.PositiveSmallIntegerField("номер вопроса", default=1)
    title = models.CharField("вопрос", max_length=300)
    description = models.TextField("пояснение", blank=True)

    class Meta:
        verbose_name = "вопрос повестки"
        verbose_name_plural = "вопросы повестки"
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return f"{self.order}. {self.title}"

    def results(self) -> dict:
        votes = self.votes.filter(is_valid=True)
        return {
            "for": votes.filter(choice=Vote.Choice.FOR).count(),
            "against": votes.filter(choice=Vote.Choice.AGAINST).count(),
            "abstain": votes.filter(choice=Vote.Choice.ABSTAIN).count(),
            "area_for": sum((vote.area for vote in votes.filter(choice=Vote.Choice.FOR)), Decimal("0")),
            "area_against": sum((vote.area for vote in votes.filter(choice=Vote.Choice.AGAINST)), Decimal("0")),
            "area_abstain": sum((vote.area for vote in votes.filter(choice=Vote.Choice.ABSTAIN)), Decimal("0")),
            "total": votes.count(),
        }

    @property
    def decision(self) -> str:
        result = self.results()
        if not result["total"]:
            return "не голосовали"
        if result["area_for"] > result["area_against"]:
            return "принято"
        return "не принято"


class Vote(models.Model):
    """Волеизъявление собственника по вопросу повестки."""

    class Choice(models.TextChoices):
        FOR = "for", "За"
        AGAINST = "against", "Против"
        ABSTAIN = "abstain", "Воздержался"

    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="votes", verbose_name="собрание")
    item = models.ForeignKey(AgendaItem, on_delete=models.CASCADE, related_name="votes", verbose_name="вопрос")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="votes", verbose_name="собственник")
    choice = models.CharField("решение", max_length=10, choices=Choice.choices)
    area = models.DecimalField("площадь (вес)", max_digits=10, decimal_places=3, default=0)
    method = models.CharField("способ идентификации", max_length=20, default="ЕСИА")
    is_valid = models.BooleanField("действителен", default=True)
    ip = models.CharField("IP", max_length=45, blank=True)
    user_agent = models.CharField("браузер", max_length=300, blank=True)
    document_hash = models.CharField("контрольная сумма", max_length=64, blank=True)
    cast_at = models.DateTimeField("проголосовано", auto_now=True)

    class Meta:
        verbose_name = "голос"
        verbose_name_plural = "голоса"
        constraints = [
            models.UniqueConstraint(fields=["item", "person"], name="uniq_vote_per_item_person")
        ]
        ordering = ["-cast_at"]

    def __str__(self) -> str:
        return f"{self.person} · {self.get_choice_display()}"

    def save(self, *args, **kwargs):
        payload = f"{self.item_id}:{self.person_id}:{self.choice}:{self.area}:{timezone.now().date()}"
        self.document_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        super().save(*args, **kwargs)


class MeetingAttendance(models.Model):
    """Отметка участия в видеоконференции ОСС."""

    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="attendances", verbose_name="собрание")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="meeting_attendances", verbose_name="участник")
    joined_at = models.DateTimeField("подключился", auto_now_add=True)
    confirmed = models.BooleanField("подтверждено правлением", default=False)
    note = models.CharField("примечание", max_length=200, blank=True)

    class Meta:
        verbose_name = "участие в видеоконференции"
        verbose_name_plural = "участие в видеоконференциях"
        constraints = [models.UniqueConstraint(fields=["meeting", "person"], name="uniq_attendance_person")]

    def __str__(self) -> str:
        return f"{self.person} → {self.meeting}"
