"""Дом, помещения, люди и права собственности."""
import re
from datetime import date

from django.conf import settings
from django.db import models


def normalize_phone(raw: str) -> str:
    """Привести телефон к виду +7XXXXXXXXXX."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits[0] in "78":
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    return f"+{digits}" if digits else ""


class House(models.Model):
    """Многоквартирный дом — корневая сущность системы."""

    class Source(models.TextChoices):
        MANUAL = "manual", "Введено вручную"
        OSM = "osm", "Яндекс.Карты"
        GIS = "gis", "ГИС ЖКХ"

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
    management_phone = models.CharField("телефон УК/ТСЖ", max_length=40, blank=True)
    management_email = models.EmailField("email УК/ТСЖ", blank=True)
    management_hours = models.CharField("часы работы", max_length=120, blank=True)
    readings_deadline_day = models.PositiveSmallIntegerField(
        "дата приёма показаний", default=25,
        help_text="До какого числа месяца житель должен передать показания.",
    )
    max_bot_token = models.CharField(
        "токен бота МАКС", max_length=300, blank=True,
        help_text="Токен из кабинета MAX для бизнеса. Хранится только на сервере.",
    )
    max_bot_enabled = models.BooleanField("отправлять уведомления в МАКС", default=False)
    max_mock_mode = models.BooleanField(
        "демо-режим МАКС", default=True,
        help_text="Сообщения не уходят в MAX, а пишутся в журнал портала.",
    )
    emergency_phone = models.CharField("аварийная служба УК", max_length=40, blank=True)
    latitude = models.DecimalField("широта", max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField("долгота", max_digits=9, decimal_places=6, null=True, blank=True)
    data_source = models.CharField(
        "источник данных", max_length=10, choices=Source.choices, default=Source.MANUAL
    )
    gis_guid = models.CharField("GUID дома в ГИС ЖКХ", max_length=60, blank=True, db_index=True)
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

    @property
    def has_coords(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    @property
    def missing_fields(self) -> list[str]:
        """Что администратору нужно дозаполнить после подтягивания из OSM."""
        checks = [
            ("cadastral_number", "кадастровый номер"),
            ("year_built", "год постройки"),
            ("total_area", "общая площадь"),
            ("wall_material", "материал стен"),
            ("roof_type", "крыша"),
            ("management", "способ управления"),
        ]
        return [label for field, label in checks if not getattr(self, field)]


class VhsConnection(models.Model):
    """Настройки подключения дома к контуру VHS. Задаёт администратор."""

    house = models.OneToOneField(
        House, on_delete=models.CASCADE, related_name="vhs", verbose_name="дом"
    )
    title = models.CharField(
        "название контура",
        max_length=120,
        blank=True,
        help_text="Например «VHS дома Садовая 52» — чтобы не путать контуры разных домов.",
    )
    is_enabled = models.BooleanField("включена", default=False)
    streamer_url = models.URLField("VHS-Streamer", blank=True, help_text="например http://127.0.0.1:8100")
    security_url = models.URLField("VHS-Security", blank=True, help_text="например http://127.0.0.1:8300")
    public_stream_base = models.URLField(
        "публичный адрес потоков",
        max_length=300,
        blank=True,
        help_text=(
            "Адрес, по которому браузеры открывают видео с автономного сервера: "
            "https://vhs.example.ru. Если пусто — используется адрес из ответа Streamer."
        ),
    )
    api_key = models.CharField("API-Key", max_length=160, blank=True)
    sso_secret = models.CharField("SSO-секрет", max_length=160, blank=True)
    verify_ssl = models.BooleanField(
        "проверять SSL-сертификат",
        default=True,
        help_text="Снимите для автономного сервера с самоподписанным сертификатом.",
    )
    timeout_seconds = models.PositiveSmallIntegerField("таймаут, сек", default=3)
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    class Meta:
        verbose_name = "подключение VHS"
        verbose_name_plural = "подключения VHS"

    def __str__(self) -> str:
        return f"VHS · {self.house}"

    @property
    def is_ready(self) -> bool:
        return bool(self.is_enabled and self.streamer_url and self.api_key)


class PortalSettings(models.Model):
    """Единые настройки портала, редактируются в админке."""

    company_name = models.CharField(
        "название организации",
        max_length=160,
        blank=True,
        help_text=(
            "Показывается в плашке на главной. Если пусто — берётся из ГИС ЖКХ "
            "или из карточки первого дома."
        ),
    )
    company_phone = models.CharField("телефон организации", max_length=40, blank=True)
    company_email = models.EmailField("email организации", blank=True)
    company_hours = models.CharField("часы работы", max_length=120, blank=True)
    company_address = models.CharField("адрес организации", max_length=200, blank=True)
    readings_deadline_day = models.PositiveSmallIntegerField(
        "дата приёма показаний", default=25,
        help_text="До какого числа месяца житель должен передать показания.",
    )
    max_bot_token = models.CharField(
        "токен бота МАКС", max_length=300, blank=True,
        help_text="Токен из кабинета MAX для бизнеса. Хранится только на сервере.",
    )
    max_bot_enabled = models.BooleanField("отправлять уведомления в МАКС", default=False)
    max_mock_mode = models.BooleanField(
        "демо-режим МАКС", default=True,
        help_text="Сообщения не уходят в MAX, а пишутся в журнал портала.",
    )
    emergency_phone = models.CharField(
        "аварийная служба",
        max_length=40,
        blank=True,
        help_text="Телефон аварийной службы организации для панели на главной.",
    )
    yandex_maps_api_key = models.CharField(
        "API-ключ Яндекс.Карт",
        max_length=200,
        blank=True,
        help_text="Ключ JavaScript API. Без ключа карта работает на OpenStreetMap.",
    )
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    class Meta:
        verbose_name = "настройки портала"
        verbose_name_plural = "настройки портала"

    def __str__(self) -> str:
        return "Настройки портала"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get(cls) -> "PortalSettings":
        settings_obj, _ = cls.objects.get_or_create(pk=1)
        return settings_obj


class CommandLog(models.Model):
    """Журнал команд, выполненных из консоли админки."""

    command = models.CharField("команда", max_length=120)
    command_line = models.CharField("строка запуска", max_length=300)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="command_logs",
        verbose_name="кто запустил",
    )
    started_at = models.DateTimeField("запущено", auto_now_add=True)
    duration_ms = models.PositiveIntegerField("длительность, мс", default=0)
    ok = models.BooleanField("успешно", default=False)
    output = models.TextField("вывод", blank=True)

    class Meta:
        verbose_name = "запись консоли"
        verbose_name_plural = "журнал консоли"
        ordering = ["-started_at"]

    def __str__(self) -> str:
        return f"{self.command} · {self.started_at:%d.%m.%Y %H:%M}"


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

    class Role(models.TextChoices):
        RESIDENT = "resident", "Собственник"
        TENANT = "tenant", "Арендатор"
        OCCUPANT = "occupant", "Совместно проживающий"
        ACTIVIST = "activist", "Старший по подъезду"
        CHAIRMAN = "chairman", "Председатель правления"
        UK = "uk", "Сотрудник УК"

    full_name = models.CharField("ФИО", max_length=150)
    phone = models.CharField("телефон", max_length=20, blank=True)
    phone_normalized = models.CharField("телефон (нормализованный)", max_length=16, blank=True, db_index=True)
    email = models.EmailField("email", blank=True)
    telegram_id = models.BigIntegerField("Telegram ID", null=True, blank=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="person",
        verbose_name="учётная запись",
    )
    is_active = models.BooleanField("активен", default=True)
    role = models.CharField(
        "роль",
        max_length=20,
        choices=Role.choices,
        default=Role.RESIDENT,
        help_text="Старший по подъезду, председатель и сотрудник УК получают доступ к панели правления.",
    )
    entrance = models.PositiveSmallIntegerField(
        "подъезд",
        null=True,
        blank=True,
        help_text="Для старшего по подъезду — какой подъезд он курирует.",
    )
    max_user_id = models.BigIntegerField(
        "MAX user_id", null=True, blank=True,
        help_text="Идентификатор жителя в мессенджере МАКС для приглашений на собрания.",
    )
    esia_id = models.CharField(
        "идентификатор ЕСИА", max_length=100, blank=True, db_index=True,
        help_text="СНИЛС или идентификатор Госуслуг, полученный при входе через ЕСИА.",
    )
    esia_linked_at = models.DateTimeField("ЕСИА привязана", null=True, blank=True)
    created_at = models.DateTimeField("создан", auto_now_add=True)

    class Meta:
        verbose_name = "человек"
        verbose_name_plural = "люди"
        ordering = ["full_name"]

    def __str__(self) -> str:
        return self.full_name

    @property
    def can_use_desk(self) -> bool:
        """Может ли открыть панель правления (не считая staff)."""
        return self.is_active and self.role in (
            self.Role.ACTIVIST,
            self.Role.CHAIRMAN,
            self.Role.UK,
        )

    def save(self, *args, **kwargs):
        self.phone_normalized = normalize_phone(self.phone)
        super().save(*args, **kwargs)


class Ownership(models.Model):
    """Право собственности: человек ↔ помещение с периодом действия."""

    premise = models.ForeignKey(Premise, on_delete=models.CASCADE, related_name="ownerships", verbose_name="помещение")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="ownerships", verbose_name="человек")
    share = models.DecimalField("доля", max_digits=6, decimal_places=4, default=1)
    is_owner = models.BooleanField("собственник", default=True)
    is_verified = models.BooleanField(
        "право подтверждено", default=False,
        help_text="Подтверждается выпиской ЕГРН или правлением — нужно для заочного голосования.",
    )
    verified_at = models.DateTimeField("подтверждено", null=True, blank=True)
    verified_until = models.DateField(
        "подтверждение действует до", null=True, blank=True,
        help_text="По умолчанию — один год с даты подтверждения.",
    )
    date_from = models.DateField("с", default=date.today)
    date_to = models.DateField("по", null=True, blank=True)

    class Meta:
        verbose_name = "право собственности"
        verbose_name_plural = "права собственности"
        ordering = ["-date_from"]

    def __str__(self) -> str:
        return f"{self.person} — {self.premise}"


class RegistrationRequest(models.Model):
    """Заявка жителя на регистрацию в системе — требует подтверждения правления."""

    class Status(models.TextChoices):
        PENDING = "pending", "На проверке"
        APPROVED = "approved", "Одобрена"
        REJECTED = "rejected", "Отклонена"

    full_name = models.CharField("ФИО", max_length=150)
    phone = models.CharField("телефон", max_length=20)
    phone_normalized = models.CharField("телефон (нормализованный)", max_length=16, blank=True, db_index=True)
    email = models.EmailField("email", blank=True)
    premise_number = models.CharField("номер помещения", max_length=20)
    comment = models.CharField("комментарий", max_length=200, blank=True)
    status = models.CharField("статус", max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField("подана", auto_now_add=True)
    reviewed_at = models.DateTimeField("рассмотрена", null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_registrations",
        verbose_name="рассмотрел",
    )
    decision_comment = models.CharField("комментарий решения", max_length=200, blank=True)

    class Meta:
        verbose_name = "заявка на регистрацию"
        verbose_name_plural = "заявки на регистрацию"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.full_name} · кв. {self.premise_number} · {self.get_status_display()}"

    def save(self, *args, **kwargs):
        self.phone_normalized = normalize_phone(self.phone)
        super().save(*args, **kwargs)


class AuditEvent(models.Model):
    """Неизменяемый след доступа к персональным данным (152-ФЗ)."""

    class Action(models.TextChoices):
        VIEW = "view", "Просмотр"
        CREATE = "create", "Создание"
        UPDATE = "update", "Изменение"
        DELETE = "delete", "Удаление"
        LOGIN = "login", "Вход"
        EXPORT = "export", "Выгрузка"

    created_at = models.DateTimeField("время", auto_now_add=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="audit_events", verbose_name="пользователь",
    )
    action = models.CharField("действие", max_length=10, choices=Action.choices)
    object_type = models.CharField("тип объекта", max_length=60, blank=True)
    object_id = models.CharField("идентификатор", max_length=40, blank=True)
    object_repr = models.CharField("объект", max_length=200, blank=True)
    path = models.CharField("адрес", max_length=300, blank=True)
    method = models.CharField("метод", max_length=8, blank=True)
    ip = models.CharField("IP", max_length=45, blank=True)
    user_agent = models.CharField("браузер", max_length=300, blank=True)
    note = models.CharField("примечание", max_length=200, blank=True)

    class Meta:
        verbose_name = "событие доступа"
        verbose_name_plural = "журнал доступа к ПДн"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self) -> str:
        return f"{self.get_action_display()} · {self.object_type} · {self.created_at:%d.%m.%Y %H:%M}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError("Журнал аудита неизменяем: запись нельзя редактировать.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Журнал аудита неизменяем: запись нельзя удалить.")


class ConsentRecord(models.Model):
    """Факт согласия на обработку персональных данных с версией и временем."""

    class Source(models.TextChoices):
        REGISTER = "register", "Регистрация"
        PORTAL = "portal", "Портал"
        PAPER = "paper", "Бумажный бланк"

    version = models.CharField("версия согласия", max_length=20, default="1.0")
    text_hash = models.CharField("хэш текста", max_length=64, blank=True)
    person = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="consents", verbose_name="человек",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="consents", verbose_name="учётная запись",
    )
    full_name = models.CharField("ФИО", max_length=150, blank=True)
    phone_normalized = models.CharField("телефон", max_length=16, blank=True, db_index=True)
    source = models.CharField("источник", max_length=10, choices=Source.choices, default=Source.REGISTER)
    accepted_at = models.DateTimeField("принято", auto_now_add=True)
    ip = models.CharField("IP", max_length=45, blank=True)
    is_active = models.BooleanField("действует", default=True)
    revoked_at = models.DateTimeField("отозвано", null=True, blank=True)

    class Meta:
        verbose_name = "согласие на обработку ПДн"
        verbose_name_plural = "согласия на обработку ПДн"
        ordering = ["-accepted_at"]

    def __str__(self) -> str:
        return f"{self.full_name or self.phone_normalized} · v{self.version}"


class Tenancy(models.Model):
    """Договор аренды помещения: определяет права арендатора."""

    premise = models.ForeignKey(
        Premise, on_delete=models.CASCADE, related_name="tenancies", verbose_name="помещение"
    )
    tenant = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="tenancies", verbose_name="арендатор"
    )
    owner = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="tenancies_as_owner", verbose_name="собственник",
    )
    number = models.CharField("номер договора", max_length=60, blank=True)
    signed_on = models.DateField("дата договора", null=True, blank=True)
    valid_from = models.DateField("действует с", null=True, blank=True)
    valid_to = models.DateField("действует по", null=True, blank=True)
    can_submit_readings = models.BooleanField(
        "может передавать показания", default=False,
        help_text="Только если это прямо предусмотрено договором аренды.",
    )
    can_view_charges = models.BooleanField(
        "может видеть начисления", default=False,
        help_text="В объёме, определённом договором аренды.",
    )
    is_active = models.BooleanField("действует", default=True)

    class Meta:
        verbose_name = "договор аренды"
        verbose_name_plural = "договоры аренды"
        ordering = ["-signed_on", "-id"]

    def __str__(self) -> str:
        return f"Аренда {self.premise} — {self.tenant}"

    @property
    def is_valid_now(self) -> bool:
        from django.utils import timezone

        today = timezone.localdate()
        if not self.is_active:
            return False
        if self.valid_from and today < self.valid_from:
            return False
        if self.valid_to and today > self.valid_to:
            return False
        return True


class ReadingDelegation(models.Model):
    """Делегирование передачи показаний от собственника/арендатора другому лицу."""

    premise = models.ForeignKey(
        Premise, on_delete=models.CASCADE, related_name="delegations", verbose_name="помещение"
    )
    owner = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="delegations_given", verbose_name="кто делегирует"
    )
    delegate = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="delegations_received", verbose_name="кому делегировано"
    )
    valid_from = models.DateField("действует с", null=True, blank=True)
    valid_to = models.DateField("действует по", null=True, blank=True)
    is_active = models.BooleanField("действует", default=True)
    created_at = models.DateTimeField("создано", auto_now_add=True)

    class Meta:
        verbose_name = "делегирование показаний"
        verbose_name_plural = "делегирования показаний"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.owner} → {self.delegate} ({self.premise})"

    @property
    def is_valid_now(self) -> bool:
        from django.utils import timezone

        today = timezone.localdate()
        if not self.is_active:
            return False
        if self.valid_from and today < self.valid_from:
            return False
        if self.valid_to and today > self.valid_to:
            return False
        return True


class EsiaSettings(models.Model):
    """Настройки подключения к ЕСИА (Госуслуги)."""

    is_enabled = models.BooleanField("включена", default=False)
    mock_mode = models.BooleanField(
        "демо-режим", default=True,
        help_text="Без реальных ключей: вход имитируется, данные не запрашиваются.",
    )
    client_id = models.CharField("идентификатор системы (client_id)", max_length=200, blank=True)
    client_secret = models.CharField("секрет (client_secret)", max_length=200, blank=True)
    redirect_uri = models.URLField("адрес возврата", max_length=300, blank=True)
    authorize_url = models.URLField(
        "адрес авторизации", max_length=300, blank=True,
        default="https://esia.gosuslugi.ru/aas/oauth2/ac",
    )
    token_url = models.URLField(
        "адрес токена", max_length=300, blank=True,
        default="https://esia.gosuslugi.ru/aas/oauth2/te",
    )
    userinfo_url = models.URLField(
        "адрес данных пользователя", max_length=300, blank=True,
        default="https://esia.gosuslugi.ru/rs/prns",
    )
    scope = models.CharField("области доступа", max_length=100, blank=True, default="openid fullname")
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    class Meta:
        verbose_name = "настройки ЕСИА"
        verbose_name_plural = "настройки ЕСИА"

    def __str__(self) -> str:
        return "ЕСИА"

    @classmethod
    def get(cls) -> "EsiaSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def is_ready(self) -> bool:
        if not self.is_enabled:
            return False
        if self.mock_mode:
            return True
        return bool(self.client_id and self.client_secret and self.redirect_uri)


class OwnershipProof(models.Model):
    """Документ, подтверждающий право собственности (выписка ЕГРН или иной)."""

    class Status(models.TextChoices):
        PENDING = "pending", "На проверке"
        APPROVED = "approved", "Подтверждено"
        REJECTED = "rejected", "Отклонено"

    person = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="ownership_proofs", verbose_name="собственник"
    )
    premise = models.ForeignKey(
        Premise, on_delete=models.CASCADE, related_name="ownership_proofs", verbose_name="помещение"
    )
    document = models.FileField("документ", upload_to="ownership/%Y/%m/")
    number = models.CharField("номер выписки", max_length=80, blank=True)
    issued_at = models.DateField("дата выписки", null=True, blank=True)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.PENDING)
    auto_check = models.CharField("автосверка", max_length=300, blank=True)
    auto_check_ok = models.BooleanField("автосверка пройдена", default=False)
    comment = models.CharField("причина отказа", max_length=200, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="ownership_proofs_reviewed", verbose_name="проверил",
    )
    reviewed_at = models.DateTimeField("проверено", null=True, blank=True)
    uploaded_at = models.DateTimeField("загружено", auto_now_add=True)

    class Meta:
        verbose_name = "подтверждение права собственности"
        verbose_name_plural = "подтверждения права собственности"
        ordering = ["-uploaded_at"]

    def __str__(self) -> str:
        return f"{self.premise} · {self.person} · {self.get_status_display()}"


def ownership_is_valid(ownership) -> bool:
    """Действительно ли подтверждение права на сегодня."""
    if not ownership.is_verified:
        return False
    if ownership.verified_until and ownership.verified_until < date.today():
        return False
    return True


class MaxMessage(models.Model):
    """Журнал сообщений, отправленных жителям через МАКС."""

    class Status(models.TextChoices):
        QUEUED = "queued", "В очереди"
        SENT = "sent", "Отправлено"
        ERROR = "error", "Ошибка"

    person = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="max_messages", verbose_name="получатель",
    )
    user_id = models.BigIntegerField("MAX user_id", null=True, blank=True)
    text = models.TextField("текст")
    status = models.CharField("статус", max_length=8, choices=Status.choices, default=Status.QUEUED)
    error = models.CharField("ошибка", max_length=300, blank=True)
    created_at = models.DateTimeField("создано", auto_now_add=True)

    class Meta:
        verbose_name = "сообщение в МАКС"
        verbose_name_plural = "сообщения в МАКС"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.person or self.user_id}: {self.text[:40]}"


class DemoRecord(models.Model):
    """Объект, созданный демонстрационным набором (для удаления в один клик)."""

    model_label = models.CharField("модель", max_length=80)
    object_id = models.PositiveIntegerField("идентификатор")
    created_at = models.DateTimeField("создано", auto_now_add=True)

    class Meta:
        verbose_name = "демо-объект"
        verbose_name_plural = "реестр демо-данных"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["model_label", "object_id"], name="uniq_demo_object")
        ]

    def __str__(self) -> str:
        return f"{self.model_label}#{self.object_id}"
