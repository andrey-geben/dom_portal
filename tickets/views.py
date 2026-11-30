from django.contrib import messages
from core.permissions import desk_required
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.models import House
from core.services import send_to_staff

from .forms import TicketForm
from .models import Ticket, TicketPhoto
from .services import (
    OPEN_STATUSES,
    apply_changes,
    notify_status_change,
    open_tickets,
    overdue_tickets,
)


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
        Ticket.objects.filter(author=person)
        .select_related("premise")
        .annotate(photos_count=Count("photos"))
        .order_by("-created_at")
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
    form = TicketForm(request.POST or None, request.FILES or None, person=person)

    if request.method == "POST" and form.is_valid():
        ticket = form.save(commit=False)
        ticket.house = house
        ticket.author = person
        ticket.status = Ticket.Status.NEW
        ticket.priority = Ticket.Priority.NORMAL
        ticket.save()

        photo = form.cleaned_data.get("photo")
        if photo:
            TicketPhoto.objects.create(
                ticket=ticket,
                image=photo,
                kind=TicketPhoto.Kind.BEFORE,
                uploaded_by=request.user,
            )

        notify_new_ticket(ticket)
        try:
            from giszhkh.outbox import enqueue_ticket

            enqueue_ticket(ticket)
        except Exception:
            pass
        messages.success(
            request,
            f"Заявка №{ticket.number} принята. Срок реакции — {ticket.due_at:%d.%m.%Y %H:%M}.",
        )
        return redirect("my_tickets")

    return render(request, "tickets/create.html", {"form": form, "house": house})


@desk_required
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


@desk_required
def desk_ticket(request, pk):
    ticket = get_object_or_404(Ticket.objects.select_related("premise", "author"), pk=pk)

    if request.method == "POST":
        action = request.POST.get("action", "save")

        if action == "take":
            old_status = ticket.status
            ticket.status = Ticket.Status.ACCEPTED
            ticket.assigned_to = (ticket.assigned_to or request.user.get_full_name() or request.user.username)[:120]
            ticket.save()
            notify_status_change(ticket, old_status)
            messages.success(request, f"Заявка №{ticket.number} принята в работу.")
            return redirect("desk_ticket", pk=ticket.pk)

        if action == "add_photo":
            image = request.FILES.get("image")
            kind = request.POST.get("kind") or TicketPhoto.Kind.BEFORE
            if image is None:
                messages.error(request, "Выберите файл изображения.")
            elif image.size > 8 * 1024 * 1024:
                messages.error(request, "Файл больше 8 МБ — сожмите фотографию.")
            else:
                TicketPhoto.objects.create(
                    ticket=ticket,
                    image=image,
                    kind=kind,
                    caption=(request.POST.get("caption") or "")[:120],
                    uploaded_by=request.user,
                )
                messages.success(request, "Фото добавлено.")
            return redirect("desk_ticket", pk=ticket.pk)

        if action == "delete_photo":
            photo = get_object_or_404(TicketPhoto, pk=request.POST.get("photo"), ticket=ticket)
            photo.image.delete(save=False)
            photo.delete()
            messages.success(request, "Фото удалено.")
            return redirect("desk_ticket", pk=ticket.pk)

        status = request.POST.get("status") or ticket.status
        old_status = ticket.status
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
            notify_status_change(ticket, old_status)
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


@desk_required
def desk_ticket_journal(request):
    """Печатная форма журнала заявок за месяц."""
    from datetime import date

    from django.http import HttpResponse

    from core.models import House
    from .pdf import build_journal_pdf
    from .models import Ticket

    house = House.objects.first()
    today = date.today()
    try:
        year = int(request.GET.get("year", today.year))
        month = int(request.GET.get("month", today.month))
    except (TypeError, ValueError):
        year, month = today.year, today.month
    year = max(2000, min(year, 2100))
    month = max(1, min(month, 12))

    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)

    tickets = (
        Ticket.objects.select_related("author")
        .filter(created_at__date__gte=start, created_at__date__lt=end)
        .order_by("created_at")
    )
    if house is not None:
        tickets = tickets.filter(house=house)

    if request.GET.get("format") == "pdf":
        content = build_journal_pdf(list(tickets), house, year, month)
        response = HttpResponse(content, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="journal-{year}-{month:02d}.pdf"'
        return response

    return render(
        request,
        "tickets/journal_print.html",
        {"tickets": tickets, "house": house, "year": year, "month": month},
    )
