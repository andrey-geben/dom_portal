from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from core.models import House
from core.services import send_to_staff

from .forms import TicketForm
from .models import Ticket


def notify_new_ticket(ticket: Ticket) -> int:
    premise = f"кв. {ticket.premise.number}" if ticket.premise else "общая зона"
    body = (
        f"Новая заявка №{ticket.number}.\n\n"
        f"Тема: {ticket.title}\n"
        f"Категория: {ticket.get_category_display()}\n"
        f"Помещение: {premise}\n"
        f"Автор: {ticket.author.full_name if ticket.author else '—'}\n"
        f"Срок: {ticket.due_at:%d.%m.%Y %H:%M}\n\n"
        f"{ticket.description}\n\n"
        "Открыть: /admin/tickets/ticket/"
    )
    return send_to_staff(f"Новая заявка №{ticket.number}: {ticket.title}", body)


@login_required
def my_tickets(request):
    person = getattr(request.user, "person", None)
    tickets = (
        Ticket.objects.filter(author=person).select_related("premise").order_by("-created_at")
        if person
        else Ticket.objects.none()
    )
    return render(request, "tickets/my_tickets.html", {"tickets": tickets, "house": House.objects.first()})


@login_required
def create_ticket(request):
    person = getattr(request.user, "person", None)
    if person is None:
        messages.error(request, "Учётная запись не привязана к жителю — обратитесь в правление.")
        return redirect("my_tickets")

    house = House.objects.first()
    form = TicketForm(request.POST or None, person=person)

    if request.method == "POST" and form.is_valid():
        ticket = form.save(commit=False)
        ticket.house = house
        ticket.author = person
        ticket.status = Ticket.Status.NEW
        ticket.priority = Ticket.Priority.NORMAL
        ticket.save()
        notify_new_ticket(ticket)
        messages.success(
            request,
            f"Заявка №{ticket.number} принята. Срок реакции — {ticket.due_at:%d.%m.%Y %H:%M}.",
        )
        return redirect("my_tickets")

    return render(request, "tickets/create.html", {"form": form, "house": house})
