"""Сервисы регистрации жителей."""
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import House, Ownership, Person, Premise, RegistrationRequest


class RegistrationError(Exception):
    """Заявку нельзя одобрить автоматически."""


def staff_emails() -> list[str]:
    """Почты сотрудников, которым уходят служебные уведомления."""
    User = get_user_model()
    return list(
        User.objects.filter(is_staff=True, is_active=True).exclude(email="").values_list("email", flat=True)
    )


def send_to_staff(subject: str, body: str) -> int:
    recipients = staff_emails()
    if not recipients:
        return 0
    send_mail(subject, body, None, recipients, fail_silently=True)
    return len(recipients)


def notify_staff(request_obj: RegistrationRequest) -> int:
    """Письмо сотрудникам о новой заявке."""
    body = (
        f"Новая заявка на регистрацию.\n\n"
        f"ФИО: {request_obj.full_name}\n"
        f"Телефон: {request_obj.phone}\n"
        f"Помещение: №{request_obj.premise_number}\n"
        f"Комментарий: {request_obj.comment or '—'}\n\n"
        "Одобрить или отклонить: /registrations/"
    )
    return send_to_staff("Новая заявка на регистрацию", body)


@transaction.atomic
def approve_registration(request_obj: RegistrationRequest, reviewer) -> Person:
    """Создать человека, учётную запись и право собственности по заявке."""
    if request_obj.status != RegistrationRequest.Status.PENDING:
        raise RegistrationError("Заявка уже рассмотрена.")

    house = House.objects.first()
    premise = Premise.objects.filter(house=house, number=request_obj.premise_number).first()
    if premise is None:
        raise RegistrationError(f"Помещение №{request_obj.premise_number} не найдено в доме.")

    person = Person.objects.filter(phone_normalized=request_obj.phone_normalized).first()
    if person is None:
        person = Person(
            full_name=request_obj.full_name,
            phone=request_obj.phone,
            email=request_obj.email,
            is_active=True,
        )
    elif not person.email and request_obj.email:
        person.email = request_obj.email

    if person.user_id is None:
        User = get_user_model()
        user, _ = User.objects.get_or_create(username=request_obj.phone_normalized)
        user.set_unusable_password()
        user.save()
        person.user = user

    person.save()
    Ownership.objects.get_or_create(premise=premise, person=person, defaults={"is_owner": True})

    request_obj.status = RegistrationRequest.Status.APPROVED
    request_obj.reviewed_at = timezone.now()
    request_obj.reviewed_by = reviewer
    request_obj.save()

    return person


@transaction.atomic
def reject_registration(request_obj: RegistrationRequest, reviewer, comment: str = "") -> None:
    if request_obj.status != RegistrationRequest.Status.PENDING:
        raise RegistrationError("Заявка уже рассмотрена.")

    request_obj.status = RegistrationRequest.Status.REJECTED
    request_obj.reviewed_at = timezone.now()
    request_obj.reviewed_by = reviewer
    request_obj.decision_comment = comment[:200]
    request_obj.save()
