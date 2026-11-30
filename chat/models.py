"""Домовой чат: обсуждения, опросы и коллективные обращения."""
from __future__ import annotations

from django.conf import settings
from django.db import models

from core.models import House, Person


class Post(models.Model):
    """Сообщение в домовом чате: обсуждение, опрос или коллективное обращение."""

    class Kind(models.TextChoices):
        MESSAGE = "message", "Сообщение"
        POLL = "poll", "Опрос"
        APPEAL = "appeal", "Коллективное обращение"

    class Status(models.TextChoices):
        OPEN = "open", "Открыто"
        SENT = "sent", "Отправлено в УК"
        ANSWERED = "answered", "Получен ответ"
        CLOSED = "closed", "Закрыто"

    house = models.ForeignKey(House, on_delete=models.CASCADE, related_name="posts", verbose_name="дом")
    author = models.ForeignKey(
        Person, on_delete=models.CASCADE, related_name="posts", verbose_name="автор"
    )
    kind = models.CharField("тип", max_length=10, choices=Kind.choices, default=Kind.MESSAGE)
    title = models.CharField("заголовок", max_length=200)
    text = models.TextField("текст", blank=True)
    status = models.CharField("статус", max_length=10, choices=Status.choices, default=Status.OPEN)
    is_pinned = models.BooleanField("закреплено", default=False)
    appeal_target = models.CharField(
        "адресат обращения", max_length=120, blank=True,
        help_text="Например: управляющая организация, администрация города.",
    )
    created_at = models.DateTimeField("создано", auto_now_add=True)

    class Meta:
        verbose_name = "сообщение чата"
        verbose_name_plural = "домовой чат"
        ordering = ["-is_pinned", "-created_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.get_kind_display()})"

    @property
    def appeal_signatures(self) -> int:
        return self.signatures.count()

    def poll_results(self):
        rows = []
        total = self.poll_votes.count()
        for option in self.options.all():
            count = option.votes.count()
            rows.append(
                {"option": option, "count": count, "percent": round(count / total * 100) if total else 0}
            )
        return rows


class PollOption(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="options", verbose_name="сообщение")
    order = models.PositiveSmallIntegerField("порядок", default=1)
    text = models.CharField("вариант ответа", max_length=200)

    class Meta:
        verbose_name = "вариант опроса"
        verbose_name_plural = "варианты опроса"
        ordering = ["order", "id"]

    def __str__(self) -> str:
        return self.text


class PollVote(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="poll_votes", verbose_name="опрос")
    option = models.ForeignKey(PollOption, on_delete=models.CASCADE, related_name="votes", verbose_name="вариант")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="poll_votes", verbose_name="кто")
    created_at = models.DateTimeField("проголосовано", auto_now_add=True)

    class Meta:
        verbose_name = "голос в опросе"
        verbose_name_plural = "голоса в опросах"
        constraints = [models.UniqueConstraint(fields=["post", "person"], name="uniq_poll_vote_person")]

    def __str__(self) -> str:
        return f"{self.person} → {self.option}"


class AppealSign(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="signatures", verbose_name="обращение")
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="appeal_signs", verbose_name="кто")
    comment = models.CharField("комментарий", max_length=200, blank=True)
    created_at = models.DateTimeField("присоединился", auto_now_add=True)
    ip = models.CharField("IP", max_length=45, blank=True)

    class Meta:
        verbose_name = "подпись обращения"
        verbose_name_plural = "подписи обращений"
        constraints = [models.UniqueConstraint(fields=["post", "person"], name="uniq_appeal_sign_person")]

    def __str__(self) -> str:
        return f"{self.person} → {self.post}"
