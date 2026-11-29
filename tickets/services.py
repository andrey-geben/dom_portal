"""Операции с заявками: очередь, сроки, закрытие."""
from datetime import date

from django.core.mail import send_mail
from django.utils import timezone

from .models import Ticket

OPEN_STATUSES = [Ticket.Status.NEW, Ticket.Status.ACCEPTED, Ticket.Status.IN_PROGRESS]
CLOSED_STATUSES = [Ticket.Status.DONE, Ticket.Status.REJECTED]


def open_tickets():
    return Ticket.objects.filter(status__in=OPEN_STATUSES)


def overdue_tickets():
    return open_tickets().filter(due_at__lt=timezone.now())


def apply_changes(ticket: Ticket, status: str, assigned_to: str, resolution: str) -> Ticket:
    """Сохранить изменение статуса и исполнителя с проверками."""
    resolution = (resolution or "").strip()

    if status == Ticket.Status.DONE and not resolution:
        raise ValueError("Чтобы закрыть заявку, опишите, что сделано.")
    if status == Ticket.Status.REJECTED and not resolution:
        raise ValueError("Укажите причину отклонения.")

    ticket.status = status
    ticket.assigned_to = (assigned_to or "").strip()[:120]
    ticket.resolution = resolution

    if status in CLOSED_STATUSES:
        ticket.closed_at = ticket.closed_at or timezone.now()
    else:
        ticket.closed_at = None

    ticket.save()
    return ticket


def notify_status_change(ticket: Ticket, old_status: str) -> int:
    """Письмо автору заявки, если статус действительно изменился."""
    if old_status == ticket.status:
        return 0

    author = ticket.author
    if not author or not author.email:
        return 0

    body = (
        f"Заявка №{ticket.number}: {ticket.title}\n\n"
        f"Новый статус: {ticket.get_status_display()}\n"
    )
    if ticket.resolution:
        body += f"\nКомментарий: {ticket.resolution}\n"
    if ticket.assigned_to:
        body += f"Исполнитель: {ticket.assigned_to}\n"
    body += "\nПосмотреть заявку: /tickets/"

    send_mail(
        f"Заявка №{ticket.number}: {ticket.get_status_display()}",
        body,
        None,
        [author.email],
        fail_silently=True,
    )
    return 1


def month_stats(today: date | None = None) -> dict:
    """Сводка по заявкам за текущий месяц."""
    today = today or date.today()
    start = today.replace(day=1)

    created = Ticket.objects.filter(created_at__date__gte=start).count()
    closed = Ticket.objects.filter(closed_at__date__gte=start).count()

    durations = [
        (ticket.closed_at - ticket.created_at).total_seconds() / 3600
        for ticket in Ticket.objects.filter(
            closed_at__date__gte=start, status=Ticket.Status.DONE
        ).only("created_at", "closed_at")
        if ticket.closed_at
    ]

    return {
        "created": created,
        "closed": closed,
        "avg_hours": (sum(durations) / len(durations)) if durations else None,
        "open": open_tickets().count(),
        "overdue": overdue_tickets().count(),
    }
