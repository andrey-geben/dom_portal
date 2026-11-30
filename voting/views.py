"""Представления модуля ОСС: проведение собрания и голосование."""
from __future__ import annotations

from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.audit import log
from core.models import House, Ownership, Person
from core.permissions import desk_required

from .forms import AgendaFormSet, MeetingForm
from .models import AgendaItem, Meeting, MeetingAttendance, Vote
from .pdf import build_protocol_pdf, build_registry_pdf


def _house() -> House | None:
    return House.objects.first()


@desk_required
def desk_meetings(request):
    meetings = Meeting.objects.all().order_by("-created_at")
    return render(request, "voting/desk_meetings.html", {"meetings": meetings, "house": _house()})


@desk_required
def desk_meeting_new(request):
    house = _house()
    if house is None:
        messages.error(request, "Сначала добавьте дом.")
        return redirect("home")

    if request.method == "POST":
        form = MeetingForm(request.POST)
        formset = AgendaFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            meeting = form.save(commit=False)
            meeting.house = house
            meeting.created_by = request.user
            meeting.save()
            formset.instance = meeting
            formset.save()
            messages.success(request, "Собрание создано. Добавьте повестку и откройте голосование.")
            return redirect("desk_meeting", pk=meeting.pk)
    else:
        form = MeetingForm(initial={"opens_at": timezone.now(), "closes_at": timezone.now() + timezone.timedelta(days=10)})
        formset = AgendaFormSet()

    return render(request, "voting/meeting_form.html", {"form": form, "formset": formset, "meeting": None})


@desk_required
def desk_meeting_edit(request, pk):
    meeting = get_object_or_404(Meeting, pk=pk)
    if meeting.status != Meeting.Status.DRAFT:
        messages.error(request, "Менять повестку можно только до открытия голосования.")
        return redirect("desk_meeting", pk=meeting.pk)

    if request.method == "POST":
        form = MeetingForm(request.POST, instance=meeting)
        formset = AgendaFormSet(request.POST, instance=meeting)
        if form.is_valid() and formset.is_valid():
            form.save()
            formset.save()
            messages.success(request, "Собрание обновлено.")
            return redirect("desk_meeting", pk=meeting.pk)
    else:
        form = MeetingForm(instance=meeting)
        formset = AgendaFormSet(instance=meeting)

    return render(request, "voting/meeting_form.html", {"form": form, "formset": formset, "meeting": meeting})


@desk_required
def desk_meeting(request, pk):
    meeting = get_object_or_404(Meeting.objects.prefetch_related("items", "votes"), pk=pk)
    items = []
    for item in meeting.items.all():
        results = item.results()
        items.append({"item": item, "results": results, "decision": item.decision})

    owners = meeting.eligible_owners()
    voters = {vote.person_id for vote in meeting.votes.all()}
    return render(
        request,
        "voting/desk_meeting.html",
        {
            "meeting": meeting,
            "items": items,
            "owners": owners,
            "voted_count": len(voters),
            "total_weight": meeting.total_weight(),
            "voted_weight": sum(
                (vote.area for vote in meeting.votes.filter(is_valid=True)), Decimal("0")
            ),
            "confirmed_attendees": meeting.attendances.filter(confirmed=True).count(),
        },
    )


@desk_required
def desk_meeting_open(request, pk):
    meeting = get_object_or_404(Meeting, pk=pk)
    if request.method != "POST":
        return redirect("desk_meeting", pk=meeting.pk)
    if meeting.status != Meeting.Status.DRAFT:
        messages.error(request, "Голосование уже запущено или завершено.")
        return redirect("desk_meeting", pk=meeting.pk)
    if not meeting.items.exists():
        messages.error(request, "Добавьте хотя бы один вопрос повестки.")
        return redirect("desk_meeting", pk=meeting.pk)

    meeting.status = Meeting.Status.OPEN
    if not meeting.opens_at:
        meeting.opens_at = timezone.now()
    if not meeting.closes_at:
        meeting.closes_at = timezone.now() + timezone.timedelta(days=10)
    meeting.save(update_fields=["status", "opens_at", "closes_at"])

    recipients = [item["person"].email for item in meeting.eligible_owners() if item["person"].email]
    for email in recipients:
        send_mail(
            f"Открыто голосование: {meeting.title}",
            (
                f"Собрание: {meeting.title}\nПовестка: {meeting.items.count()} вопрос(ов).\n"
                f"Голосование до {meeting.closes_at:%d.%m.%Y %H:%M}.\n"
                "Проголосуйте в кабинете: /my/voting/"
            ),
            from_email=None,
            recipient_list=[email],
            fail_silently=True,
        )
    messages.success(request, f"Голосование открыто. Уведомлений отправлено: {len(recipients)}.")
    log(request, "update", meeting, note="ОСС: голосование открыто")
    return redirect("desk_meeting", pk=meeting.pk)


@desk_required
def desk_meeting_close(request, pk):
    meeting = get_object_or_404(Meeting, pk=pk)
    if request.method != "POST":
        return redirect("desk_meeting", pk=meeting.pk)
    if meeting.status != Meeting.Status.OPEN:
        messages.error(request, "Голосование не открыто.")
        return redirect("desk_meeting", pk=meeting.pk)

    meeting.status = Meeting.Status.CLOSED
    meeting.protocol_date = timezone.localdate()
    if not meeting.protocol_number:
        meeting.protocol_number = f"{meeting.pk}/ОСС-{meeting.protocol_date:%Y}"
    meeting.save(update_fields=["status", "protocol_date", "protocol_number"])
    try:
        from giszhkh.outbox import enqueue_meeting

        enqueue_meeting(meeting)
    except Exception:
        pass

    messages.success(request, f"Голосование завершено. Протокол № {meeting.protocol_number}.")
    log(request, "update", meeting, note="ОСС: голосование завершено")
    return redirect("desk_meeting", pk=meeting.pk)


@login_required
def my_meetings(request):
    person = getattr(request.user, "person", None)
    if person is None:
        return render(request, "voting/my_meetings.html", {"meetings": [], "person": None})

    house = House.objects.filter(premises__ownerships__person=person).first()
    meetings = Meeting.objects.filter(house=house).exclude(status=Meeting.Status.DRAFT).prefetch_related("items")
    rows = []
    for meeting in meetings:
        rows.append(
            {
                "meeting": meeting,
                "voted": meeting.votes.filter(person=person).count(),
                "items": meeting.items.count(),
            }
        )
    return render(request, "voting/my_meetings.html", {"rows": rows, "person": person, "house": house})


def _vote_area(meeting: Meeting, person: Person) -> Decimal:
    rows = Ownership.objects.filter(
        premise__house=meeting.house, person=person, is_owner=True
    ).values_list("premise__area", "share")
    return sum(((area or Decimal("0")) * (share or Decimal("1")) for area, share in rows), Decimal("0"))


@login_required
def my_vote(request, pk):
    meeting = get_object_or_404(Meeting.objects.prefetch_related("items"), pk=pk)
    person = getattr(request.user, "person", None)
    if person is None:
        raise Http404("Собрание не найдено")

    area = _vote_area(meeting, person)
    if area <= 0:
        messages.error(request, "Вы не являетесь собственником в этом доме — голосовать нельзя.")
        return redirect("my_meetings")
    if not meeting.is_open:
        messages.error(request, "Голосование закрыто или ещё не началось.")
        return redirect("my_meetings")

    remote = meeting.form in (Meeting.Form.ABSENTEE, Meeting.Form.VIDEO)
    if remote:
        from core.models import ownership_is_valid

        verified = any(
            ownership_is_valid(ownership)
            for ownership in Ownership.objects.filter(
                person=person, premise__house=meeting.house, is_owner=True
            )
        )
        if not verified:
            messages.warning(
                request,
                "Для заочного и дистанционного участия подтвердите право собственности документом.",
            )
            return redirect("my_ownership")

    if request.method == "POST":
        if not person.esia_id:
            messages.error(request, "Для голосования привяжите ЕСИА в кабинете.")
            return redirect("my_esia_link")

        saved = 0
        for item in meeting.items.all():
            choice = request.POST.get(f"item_{item.pk}")
            if choice not in dict(Vote.Choice.choices):
                continue
            Vote.objects.update_or_create(
                item=item,
                person=person,
                defaults={
                    "meeting": meeting,
                    "choice": choice,
                    "area": area,
                    "method": "ЕСИА",
                    "is_valid": True,
                    "ip": request.META.get("REMOTE_ADDR", ""),
                    "user_agent": request.META.get("HTTP_USER_AGENT", "")[:300],
                },
            )
            saved += 1
        log(request, "update", meeting, note=f"ОСС: проголосовано по {saved} вопросам")
        messages.success(request, f"Голос учтён по {saved} вопрос(ам).")
        return redirect("my_meetings")

    votes = {vote.item_id: vote for vote in meeting.votes.filter(person=person)}
    rows = [
        {"item": item, "choice": votes[item.pk].choice if item.pk in votes else ""}
        for item in meeting.items.all()
    ]
    return render(
        request,
        "voting/my_vote.html",
        {
            "meeting": meeting,
            "items": rows,
            "votes": votes,
            "area": area,
            "person": person,
            "choices": Vote.Choice.choices,
        },
    )


@login_required
def protocol_pdf(request, pk):
    meeting = get_object_or_404(Meeting.objects.prefetch_related("items", "votes"), pk=pk)
    person = getattr(request.user, "person", None)
    if not (request.user.is_staff or getattr(person, "can_use_desk", False) or meeting.votes.filter(person=person).exists()):
        raise Http404("Протокол не найден")

    content = build_protocol_pdf(meeting)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="protocol-{meeting.pk}.pdf"'
    return response


@desk_required
def registry_pdf(request, pk):
    meeting = get_object_or_404(Meeting, pk=pk)
    content = build_registry_pdf(meeting)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="registry-{meeting.pk}.pdf"'
    return response


@login_required
def my_meeting_join(request, pk):
    """Отметка участия в видеоконференции."""
    meeting = get_object_or_404(Meeting, pk=pk)
    person = getattr(request.user, "person", None)
    if person is None:
        raise Http404("Собрание не найдено")
    if meeting.form != Meeting.Form.VIDEO or not meeting.video_url:
        messages.error(request, "Это собрание не проводится в режиме видеоконференции.")
        return redirect("my_meetings")
    if not meeting.is_open:
        messages.error(request, "Голосование не активно.")
        return redirect("my_meetings")

    if request.method == "POST":
        code = (request.POST.get("code") or "").strip()
        if meeting.video_code and code != meeting.video_code:
            messages.error(request, "Неверный код конференции. Код называет ведущий собрания.")
            return redirect("my_vote", pk=meeting.pk)

        attendance, created = MeetingAttendance.objects.get_or_create(
            meeting=meeting, person=person,
            defaults={"confirmed": bool(meeting.video_code and code == meeting.video_code)},
        )
        if not created and meeting.video_code and not attendance.confirmed:
            attendance.confirmed = True
            attendance.save(update_fields=["confirmed"])

        log(request, "update", meeting, note="ОСС: отмечено участие в видеоконференции")
        messages.success(request, "Участие отмечено. Ссылка на конференцию — на экране голосования.")
        return redirect("my_vote", pk=meeting.pk)

    return redirect("my_vote", pk=meeting.pk)


@desk_required
def meeting_ballots_pdf(request, pk):
    """Печатные бюллетени для всех собственников дома."""
    from .ballots import build_ballots_pdf

    meeting = get_object_or_404(Meeting.objects.prefetch_related("items"), pk=pk)
    owners = meeting.eligible_owners()
    content = build_ballots_pdf(meeting, owners)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="ballots-{meeting.pk}.pdf"'
    return response


@login_required
def my_ballot_pdf(request, pk):
    """Личный бюллетень собственника."""
    from .ballots import build_personal_ballot_pdf

    meeting = get_object_or_404(Meeting.objects.prefetch_related("items"), pk=pk)
    person = getattr(request.user, "person", None)
    if person is None:
        raise Http404("Бюллетень не найден")

    owner = next((item for item in meeting.eligible_owners() if item["person"].pk == person.pk), None)
    if owner is None:
        raise Http404("Вы не являетесь собственником в этом доме")

    content = build_personal_ballot_pdf(meeting, owner)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="ballot-{meeting.pk}.pdf"'
    return response


@desk_required
def desk_meeting_notify_max(request, pk):
    """Приглашения жителям через MAX Bot API."""
    from core.maxbot import meeting_invite_text, send_message

    meeting = get_object_or_404(Meeting, pk=pk)
    if request.method != "POST":
        return redirect("desk_meeting", pk=meeting.pk)
    if meeting.platform != Meeting.Platform.MAX:
        messages.error(request, "Собрание проводится на другой платформе — приглашение отправьте сами.")
        return redirect("desk_meeting", pk=meeting.pk)

    text = meeting_invite_text(meeting)
    sent = 0
    for owner in meeting.eligible_owners():
        person = owner["person"]
        if not person.max_user_id:
            continue
        record = send_message(person, text)
        if record.status == "sent":
            sent += 1

    log(request, "update", meeting, note=f"ОСС: приглашения в МАКС ({sent})")
    messages.success(request, f"Приглашений отправлено: {sent}. Журнал — в админке, раздел «Сообщения в МАКС».")
    return redirect("desk_meeting", pk=meeting.pk)
