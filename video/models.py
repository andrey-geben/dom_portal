"""Реестр камер дома и связь с контуром VHS."""
from django.db import models


class Camera(models.Model):
    """Камера в реестре портала; поток берётся из VHS-Streamer."""

    class Place(models.TextChoices):
        YARD = "yard", "Территория"
        ENTRANCE = "entrance", "Вход и вестибюль"
        LIFT_HALL = "lift_hall", "Лифтовой холл"
        STAIRS = "stairs", "Лестница"
        LIFT = "lift", "Кабина лифта"
        BASEMENT = "basement", "Подвал"
        ROOF = "roof", "Крыша"
        PARKING = "parking", "Парковка"

    name = models.CharField("название", max_length=120)
    place = models.CharField("место", max_length=20, choices=Place.choices, default=Place.ENTRANCE)
    floor = models.SmallIntegerField("этаж", null=True, blank=True)
    stream_path = models.CharField("путь потока VHS", max_length=120, unique=True, blank=True)
    vhs_camera_id = models.CharField("ID камеры в VHS", max_length=60, blank=True)
    is_active = models.BooleanField("активна", default=True)
    sort_order = models.PositiveSmallIntegerField("порядок", default=0)
    notes = models.CharField("примечания", max_length=200, blank=True)

    class Meta:
        verbose_name = "камера"
        verbose_name_plural = "камеры"
        ordering = ["sort_order", "name"]

    def __str__(self) -> str:
        return self.name
