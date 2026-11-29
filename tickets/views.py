from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.models import House
from core.services import send_to_staff

from .forms import TicketForm
from .models import Ticket
from .services import OPEN_STATUSES, apply_changes, open_tickets, overdue_tickets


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


@staff_member_required
def desk_tickets(request):
    status_filter = request.GET.get("status", "open")
    category = request.GET.get("category", "")
    only_overdue = request.GET.get("overdue") == "1"

    tickets = Ticket.objects.select_related("premise", "author")

    if only_overdue:
        tickets = tickets.filter(status__in=OPEN_STATUSES, due_at__lt=timezone.now())
    elif status_filter == "open":
        tickets = tickets.filter(status__in=OPEN_STATUSES)
    elif status_filter != "all":
        tickets = tickets.filter(status=status_filter)

    if category:
        tickets = tickets.filter(category=category)

    if status_filter == "open" or only_overdue:
        tickets = tickets.order_by("due_at")
    else:
        tickets = tickets.order_by("-created_at")

    return render(
        request,
        "tickets/desk_tickets.html",
        {
            "tickets": tickets,
            "status_filter": status_filter,
            "category": category,
            "only_overdue": only_overdue,
            "categories": Ticket.Category.choices,
            "open_count": open_tickets().count(),
            "overdue_count": overdue_tickets().count(),
            "house": House.objects.first(),
        },
    )


@staff_member_required
def desk_ticket(request, pk):
    ticket = get_object_or_404(Ticket.objects.select_related("premise", "author"), pk=pk)

    if request.method == "POST":
        action = request.POST.get("action", "save")

        if action == "take":
            ticket.status = Ticket.Status.ACCEPTED
            ticket.assigned_to = (ticket.assigned_to or request.user.get_full_name() or request.user.username)[:120]
            ticket.save()
            messages.success(request, f"Заявка №{ticket.number} принята в работу.")
            return redirect("desk_ticket", pk=ticket.pk)

        status = request.POST.get("status") or ticket.status
        try:
            apply_changes(
                ticket,
                status=status,
                assigned_to=request.POST.get("assigned_to", ""),
                resolution=request.POST.get("resolution", ""),
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Заявка №{ticket.number} сохранена.")
        return redirect("desk_ticket", pk=ticket.pk)

    return render(
        request,
        "tickets/desk_ticket.html",
        {
            "ticket": ticket,
            "statuses": Ticket.Status.choices,
            "house": House.objects.first(),
        },
    )
