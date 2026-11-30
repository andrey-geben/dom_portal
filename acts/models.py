"""Акты выполненных работ и соглашение об электронной подписи (ПЭП)."""
from __future__ import annotations

import hashlib
import secrets
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import House, Person


class Agreement(models.Model):
    """Соглашение об использовании простой электронной подписи (63-ФЗ)."""

    house = models.OneToOneField(
        House, on_delete=models.CASCADE, related_name="signature_agreement",
        verbose_name="дом",
    )
    number = models.CharField("номер соглашения", max_length=40, blank=True)
    signed_on = models.DateField("дата соглашения", null=True, blank=True)
    protocol = models.CharField(
        "протокол ОСС", max_length=60, blank=True,
        help_text="Номер и дата протокола общего собрания, которым выбран представитель.",
    )
    representative = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="agreements", verbose_name="представитель собственников",
    )
    is_active = models.BooleanField("действует", default=False)
    text = models.TextField(
        "текст соглашения",
        blank=True,
        help_text="Если пусто — выводится типовой текст, утверждённый порталом.",
    )
    created_at = models.DateTimeField("создано", auto_now_add=True)
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    class Meta:
        verbose_name = "соглашение о ПЭП"
        verbose_name_plural = "соглашения о ПЭП"

    def __str__(self) -> str:
        return f"Соглашение по {self.house}"

    def save(self, *args, **kwargs):
        if not self.text:
            self.text = DEFAULT_AGREEMENT_TEXT
        super().save(*args, **kwargs)

    @property
    def is_ready(self) -> bool:
        return bool(self.is_active and self.representative_id and self.number)


DEFAULT_AGREEMENT_TEXT = (
    "Соглашение об использовании простой электронной подписи\n\n"
    "Собственники помещений многоквартирного дома в лице представителя, уполномоченного "
    "общим собранием собственников, и управляющая организация договорились об использовании "
    "простой электронной подписи (ПЭП) при подписании актов выполненных работ по содержанию "
    "и текущему ремонту общего имущества.\n\n"
    "Простая электронная подпись применяется в соответствии с Федеральным законом "
    "от 06.04.2011 № 63-ФЗ «Об электронной подписи». Ключом ПЭП является одноразовый код, "
    "направляемый представителю собственников на контакт, указанный в портале. "
    "Каждое подписание фиксируется датой, временем, адресом сетевого подключения и "
    "контрольной суммой документа.\n\n"
    "Стороны признают юридическую силу документов, подписанных ПЭП в порядке настоящего "
    "соглашения, равной документам на бумажном носителе."
)


class Act(models.Model):
    """Акт выполненных работ по содержанию и текущему ремонту (форма 761/пр)."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Черновик"
        SIGNING = "signing", "На подписании"
        SIGNED = "signed", "Подписан"
        REJECTED = "rejected", "Отклонён"

    house = models.ForeignKey(House, on_delete=models.CASCADE, related_name="acts", verbose_name="дом")
    number = models.CharField("номер акта", max_length=40)
    period = models.DateField("отчётный месяц", help_text="первое число месяца")
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.DRAFT)

    contractor_name = models.CharField("исполнитель", max_length=200, blank=True)
    contractor_inn = models.CharField("ИНН исполнителя", max_length=20, blank=True)

    representative = models.ForeignKey(
        Person, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="acts_to_sign", verbose_name="представитель собственников",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="acts_created", verbose_name="подготовил",
    )

    comment = models.TextField("замечания", blank=True)
    sign_code_hash = models.CharField("хэш кода подписания", max_length=64, blank=True)
    sign_code_sent_at = models.DateTimeField("код отправлен", null=True, blank=True)
    signed_at = models.DateTimeField("подписан", null=True, blank=True)
    document_hash = models.CharField("контрольная сумма", max_length=64, blank=True)

    created_at = models.DateTimeField("создан", auto_now_add=True)
    updated_at = models.DateTimeField("обновлён", auto_now=True)

    class Meta:
        verbose_name = "акт выполненных работ"
        verbose_name_plural = "акты выполненных работ"
        ordering = ["-period", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["house", "number"], name="uniq_act_number_per_house")
        ]

    def __str__(self) -> str:
        return f"Акт № {self.number} от {self.period:%m.%Y}"

    @property
    def total(self) -> Decimal:
        return sum((item.sum for item in self.items.all()), Decimal("0"))

    def content_hash(self) -> str:
        """Контрольная сумма содержания акта — фиксируется при подписании."""
        parts = [
            f"act:{self.pk}",
            f"number:{self.number}",
            f"period:{self.period:%Y-%m}",
            f"house:{self.house_id}",
            f"contractor:{self.contractor_name}:{self.contractor_inn}",
            f"total:{self.total}",
        ]
        for item in self.items.all().order_by("order", "id"):
            parts.append(f"item:{item.order}:{item.title}:{item.unit}:{item.quantity}:{item.price}")
        return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()

    def issue_sign_code(self) -> str:
        """Выпустить одноразовый код ПЭП для представителя и сохранить его хэш."""
        code = f"{secrets.randbelow(1_000_000):06d}"
        self.sign_code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
        self.sign_code_sent_at = timezone.now()
        self.save(update_fields=["sign_code_hash", "sign_code_sent_at"])
        return code

    def check_sign_code(self, code: str) -> bool:
        if not self.sign_code_hash or not code:
            return False
        digest = hashlib.sha256(code.strip().encode("utf-8")).hexdigest()
        return secrets.compare_digest(digest, self.sign_code_hash)

    def sign(self, person: Person, ip: str, user_agent: str, code: str) -> "ActSignature":
        if not self.check_sign_code(code):
            raise ValueError("Неверный код подписания.")
        if self.status != Act.Status.SIGNING:
            raise ValueError("Акт не находится на подписании.")

        digest = self.content_hash()
        signature = ActSignature.objects.create(
            act=self,
            person=person,
            role=ActSignature.Role.REPRESENTATIVE,
            document_hash=digest,
            ip=ip or "",
            user_agent=(user_agent or "")[:300],
        )
        self.status = Act.Status.SIGNED
        self.signed_at = timezone.now()
        self.document_hash = digest
        self.sign_code_hash = ""
        self.save(update_fields=["status", "signed_at", "document_hash", "sign_code_hash"])
        return signature


class ActItem(models.Model):
    act = models.ForeignKey(Act, on_delete=models.CASCADE, related_name="items", verbose_name="акт")
    order = models.PositiveSmallIntegerField("порядок", default=1)
    title = models.CharField("вид работ", max_length=300)
    unit = models.CharField("единица", max_length=20, default="м²")
    quantity = models.DecimalField("объём", max_digits=10, decimal_places=3, default=0)
    price = models.DecimalField("цена, ₽", max_digits=10, decimal_places=2, default=0)

    class Meta:
        verbose_name = "работа в акте"
        verbose_name_plural = "работы в акте"
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return self.title

    @property
    def sum(self) -> Decimal:
        return (self.quantity or Decimal("0")) * (self.price or Decimal("0"))


class ActSignature(models.Model):
    """Отметка о подписании акта простой электронной подписью."""

    class Role(models.TextChoices):
        REPRESENTATIVE = "resident", "Представитель собственников"
        CONTRACTOR = "contractor", "Управляющая организация"

    act = models.ForeignKey(Act, on_delete=models.CASCADE, related_name="signatures", verbose_name="акт")
    person = models.ForeignKey(Person, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="подписант")
    role = models.CharField("роль", max_length=12, choices=Role.choices)
    method = models.CharField("способ", max_length=20, default="ПЭП")
    document_hash = models.CharField("контрольная сумма", max_length=64)
    ip = models.CharField("IP", max_length=45, blank=True)
    user_agent = models.CharField("браузер", max_length=300, blank=True)
    signed_at = models.DateTimeField("подписано", auto_now_add=True)

    class Meta:
        verbose_name = "подпись акта"
        verbose_name_plural = "подписи акта"
        ordering = ["signed_at"]

    def __str__(self) -> str:
        return f"{self.get_role_display()} · {self.signed_at:%d.%m.%Y %H:%M}"
