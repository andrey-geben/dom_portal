"""Напоминания о голосовании ОСС."""
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from voting.models import Meeting, Vote


class Command(BaseCommand):
    help = "Напоминает собственникам, ещё не проголосовавшим на открытом ОСС"

    def handle(self, *args, **options):
        now = timezone.now()
        meetings = Meeting.objects.filter(status=Meeting.Status.OPEN).prefetch_related("items", "votes")
        sent = 0

        for meeting in meetings:
            if meeting.closes_at and meeting.closes_at < now:
                continue
            if meeting.opens_at and meeting.opens_at > now:
                continue

            voted = set(meeting.votes.values_list("person_id", flat=True))
            for owner in meeting.eligible_owners():
                person = owner["person"]
                if person.pk in voted or not person.email:
                    continue
                send_mail(
                    f"Напоминание: голосование «{meeting.title}»",
                    (
                        f"Вы ещё не проголосовали по повестке ОСС.\n"
                        f"Вопросов: {meeting.items.count()}.\n"
                        f"Голосование до {meeting.closes_at:%d.%m.%Y %H:%M}.\n"
                        "Кабинет: /my/voting/"
                    ),
                    from_email=None,
                    recipient_list=[person.email],
                    fail_silently=True,
                )
                sent += 1

        self.stdout.write(self.style.SUCCESS(f"Напоминаний отправлено: {sent}"))
