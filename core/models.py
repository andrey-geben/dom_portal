"""Дом, помещения, люди и права собственности."""
from datetime import date

from django.db import models


class House(models.Model):
    """Многоквартирный дом — корневая сущность системы."""

    name = models.CharField("название", max_length=120, default="Дом")
    city = models.CharField("город", max_length=80, default="Нижний Тагил")
    address = models.CharField("адрес", max_length=200)
    cadastral_number = models.CharField("кадастровый номер", max_length=40, blank=True)
    year_built = models.PositiveSmallIntegerField("год постройки", null=True, blank=True)
    floors = models.PositiveSmallIntegerField("этажей", default=1)
    entrances = models.PositiveSmallIntegerField("подъездов", default=1)
    total_area = models.DecimalField("общая площадь, м²", max_digits=10, decimal_places=2, null=True, blank=True)
    living_area = models.DecimalField("жилая площадь, м²", max_digits=10, decimal_places=2, null=True, blank=True)
    wall_material = models.CharField("материал стен", max_length=80, blank=True)
    roof_type = models.CharField("крыша", max_length=80, blank=True)
    management = models.CharField("управление", max_length=120, blank=True)
    notes = models.TextField("примечания", blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)
    updated_at = models.DateTimeField("обновлён", auto_now=True)

    class Meta:
        verbose_name = "дом"
        verbose_name_plural = "дома"
        ordering = ["city", "address"]

    def __str__(self) -> str:
        return f"{self.city}, {self.address}"

    @property
    def apartments_count(self) -> int:
        return self.premises.filter(kind=Premise.Kind.APARTMENT).count()

    @property
    def premises_count(self) -> int:
        return self.premises.count()


class Premise(models.Model):
    """Помещение: квартира, нежилое, машиноместо, кладовая."""

    class Kind(models.TextChoices):
        APARTMENT = "apartment", "Квартира"
        NONRESIDENTIAL = "nonresidential", "Нежилое"
        PARKING = "parking", "Машиноместо"
        STORAGE = "storage", "Кладовая"

    house = models.ForeignKey(House, on_delete=models.CASCADE, related_name="premises", verbose_name="дом")
    number = models.CharField("номер", max_length=20)
    kind = models.CharField("тип", max_length=20, choices=Kind.choices, default=Kind.APARTMENT)
    floor = models.SmallIntegerField("этаж", null=True, blank=True)
    area = models.DecimalField("площадь, м²", max_digits=8, decimal_places=2, null=True, blank=True)
    rooms = models.PositiveSmallIntegerField("комнат", null=True, blank=True)
    cadastral_number = models.CharField("кадастровый номер", max_length=40, blank=True)

    class Meta:
        verbose_name = "помещение"
        verbose_name_plural = "помещения"
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(fields=["house", "number"], name="uniq_premise_number_per_house"),
        ]

    def __str__(self) -> str:
        return f"№{self.number} ({self.get_kind_display()})"


class Person(models.Model):
    """Собственник или наниматель."""

    full_name = models.CharField("ФИО", max_length=150)
    phone = models.CharField("телефон", max_length=20, blank=True)
    email = models.EmailField("email", blank=True)
    telegram_id = models.BigIntegerField("Telegram ID", null=True, blank=True)
    is_active = models.BooleanField("активен", default=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        verbose_name = "человек"
        verbose_name_plural = "люди"
        ordering = ["full_name"]

    def __str__(self) -> str:
        return self.full_name


class Ownership(models.Model):
    """Право собственности: человек ↔ помещение с периодом действия."""

    premise = models.ForeignKey(Premise, on_delete=models.CASCADE, related_name="ownerships", verbose_name="помещение")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="ownerships", verbose_name="человек")
    share = models.DecimalField("доля", max_digits=6, decimal_places=4, default=1)
    is_owner = models.BooleanField("собственник", default=True)
    date_from = models.DateField("с", default=date.today)
    date_to = models.DateField("по", null=True, blank=True)

    class Meta:
        verbose_name = "право собственности"
        verbose_name_plural = "права собственности"
        ordering = ["-date_from"]

    def __str__(self) -> str:
        return f"{self.person} — {self.premise}"
