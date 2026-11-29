"""Операции с заявками: очередь, сроки, закрытие."""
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
