"""Домовой чат: лента, опросы и коллективные обращения."""
from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from core.audit import log
from core.models import House
from core.permissions import desk_required

from .models import AppealSign, PollOption, PollVote, Post


def _person(user):
    return getattr(user, "person", None)


def _house_of(person):
    if person is None:
        return None
    return House.objects.filter(premises__ownerships__person=person).first() or House.objects.first()


@login_required
def chat_feed(request):
    person = _person(request.user)
    if person is None:
        return render(request, "chat/feed.html", {"posts": [], "person": None})

    house = _house_of(person)
    posts = Post.objects.filter(house=house).prefetch_related("options", "poll_votes", "signatures")

    if request.method == "POST":
        kind = request.POST.get("kind", Post.Kind.MESSAGE)
        title = (request.POST.get("title") or "").strip()
        text = (request.POST.get("text") or "").strip()
        if not title:
            messages.error(request, "Укажите заголовок.")
            return redirect("chat_feed")

        post = Post.objects.create(
            house=house, author=person, kind=kind, title=title[:200], text=text,
            appeal_target=(request.POST.get("appeal_target") or "")[:120],
        )
        if kind == Post.Kind.POLL:
            for index, line in enumerate((request.POST.get("options") or "").splitlines(), start=1):
                line = line.strip()
                if line:
                    PollOption.objects.create(post=post, order=index, text=line[:200])
        log(request, "create", post, note="Домовой чат: новое сообщение")
        messages.success(request, "Опубликовано.")
        return redirect("chat_feed")

    rows = []
    for post in posts:
        voted = post.poll_votes.filter(person=person).first()
        signed = post.signatures.filter(person=person).exists()
        rows.append(
            {
                "post": post,
                "voted": voted,
                "signed": signed,
                "results": post.poll_results() if post.kind == Post.Kind.POLL else [],
                "signatures": post.signatures.count(),
            }
        )

    return render(request, "chat/feed.html", {"rows": rows, "person": person, "house": house})


@login_required
def chat_vote(request, pk):
    post = get_object_or_404(Post, pk=pk, kind=Post.Kind.POLL)
    person = _person(request.user)
    if person is None or request.method != "POST":
        raise Http404("Опрос не найден")

    option = get_object_or_404(PollOption, pk=request.POST.get("option"), post=post)
    PollVote.objects.update_or_create(post=post, person=person, defaults={"option": option})
    messages.success(request, "Голос учтён.")
    return redirect("chat_feed")


@login_required
def chat_sign(request, pk):
    post = get_object_or_404(Post, pk=pk, kind=Post.Kind.APPEAL)
    person = _person(request.user)
    if person is None or request.method != "POST":
        raise Http404("Обращение не найдено")

    if post.status != Post.Status.OPEN:
        messages.error(request, "Обращение уже отправлено.")
        return redirect("chat_feed")

    AppealSign.objects.get_or_create(
        post=post, person=person,
        defaults={"comment": (request.POST.get("comment") or "")[:200],
                  "ip": request.META.get("REMOTE_ADDR", "")},
    )
    log(request, "update", post, note="Коллективное обращение: присоединился")
    messages.success(request, "Вы присоединились к обращению.")
    return redirect("chat_feed")


@desk_required
def desk_chat(request, pk=None):
    house = House.objects.first()
    posts = Post.objects.filter(house=house).prefetch_related("options", "poll_votes", "signatures")

    if request.method == "POST" and pk:
        post = get_object_or_404(Post, pk=pk)
        action = request.POST.get("action")
        if action == "pin":
            post.is_pinned = not post.is_pinned
        elif action == "sent":
            post.status = Post.Status.SENT
        elif action == "answered":
            post.status = Post.Status.ANSWERED
        elif action == "close":
            post.status = Post.Status.CLOSED
        post.save()
        messages.success(request, "Статус обновлён.")
        return redirect("desk_chat")

    return render(request, "chat/desk_chat.html", {"posts": posts, "house": house})
