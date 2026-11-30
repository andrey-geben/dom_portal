"""Полный демонстрационный набор данных по всем разделам портала."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.utils import timezone

from acts.models import Act, ActItem, ActSignature, Agreement
from chat.models import AppealSign, PollOption, PollVote, Post
from core.models import (
    ConsentRecord,
    House,
    Ownership,
    OwnershipProof,
    Person,
    PortalSettings,
    Premise,
    Tenancy,
)
from giszhkh.models import GisMessage, GisSettings
from keys.models import Key, KeyIssue, StoragePlace
from meters.models import Meter, Reading
from voting.models import AgendaItem, Meeting, MeetingAttendance, Vote


class Command(BaseCommand):
    help = "Создаёт демонстрационные данные во всех разделах (идемпотентно)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--register-existing", action="store_true",
            help="Записать в реестр уже существующие объекты (для баз, созданных до появления реестра)",
        )

    def handle(self, *args, **options):
        from core.demo import record_new, snapshot

        if options.get("register_existing"):
            recorded = record_new({label: 0 for label in snapshot()})
            self.stdout.write(self.style.SUCCESS(f"В реестр записано объектов: {recorded}"))
            return

        before = snapshot()
        call_command("seed_demo", verbosity=0)

        house = House.objects.first()
        admin = get_user_model().objects.filter(is_superuser=True, username="admin").first()
        owner = Person.objects.filter(role="chairman").first() or Person.objects.first()
        premise = Premise.objects.filter(house=house).first()

        portal = PortalSettings.get()
        portal.max_bot_enabled = True
        portal.max_mock_mode = True
        portal.save()

        # подтверждение права и аренда
        Ownership.objects.filter(person=owner, premise=premise).update(
            is_verified=True, verified_at=timezone.now(),
            verified_until=timezone.localdate() + timedelta(days=365),
        )
        if owner and owner.max_user_id is None:
            owner.max_user_id = 555000111
            owner.save(update_fields=["max_user_id"])

        # согласие
        ConsentRecord.objects.get_or_create(
            phone_normalized=owner.phone_normalized, version="1.0",
            defaults={"full_name": owner.full_name, "source": ConsentRecord.Source.REGISTER},
        )

        # акт с подписями
        agreement, _ = Agreement.objects.get_or_create(
            house=house,
            defaults=dict(
                number="1/2026", signed_on=date(2026, 8, 25), protocol="№ 1 от 25.08.2026",
                representative=owner, is_active=True,
            ),
        )
        act, created = Act.objects.get_or_create(
            house=house, number="1/2026",
            defaults=dict(
                period=date(2026, 9, 1), contractor_name="ТСЖ «На садовой»",
                representative=owner, status=Act.Status.SIGNED,
                signed_at=timezone.now(), document_hash="demo" * 16,
            ),
        )
        if created or not act.items.exists():
            for index, data in enumerate([
                dict(title="Промывка системы отопления", unit="м", quantity=420, price=35),
                dict(title="Замена ламп в МОП", unit="шт", quantity=48, price=120),
                dict(title="Уборка придомовой территории", unit="м²", quantity=1200, price=12),
            ], start=1):
                ActItem.objects.get_or_create(act=act, order=index, defaults=data)
        ActSignature.objects.get_or_create(
            act=act, role=ActSignature.Role.REPRESENTATIVE,
            defaults=dict(person=owner, document_hash=act.document_hash or "demo", method=ActSignature.Method.PEP),
        )
        ActSignature.objects.get_or_create(
            act=act, role=ActSignature.Role.CONTRACTOR,
            defaults=dict(person=owner, document_hash=act.document_hash or "demo", method=ActSignature.Method.UKEP),
        )

        # ОСС: видеоконференция с голосами
        meeting, created = Meeting.objects.get_or_create(
            external_id="", house=house, title="Выбор совета дома и текущий ремонт 2027",
            defaults=dict(
                form=Meeting.Form.VIDEO, platform=Meeting.Platform.MAX, status=Meeting.Status.OPEN,
                opens_at=timezone.now() - timedelta(days=1),
                closes_at=timezone.now() + timedelta(days=9),
                video_url="https://max.ru/join/demo-room", video_code="4821",
                video_note="Подключение в 19:00 по МАКС", initiator="Совет дома",
            ),
        )
        for index, question in enumerate([
            "Утвердить состав совета дома",
            "Утвердить план текущего ремонта на 2027 год",
            "Разрешить установку шлагбаума",
        ], start=1):
            AgendaItem.objects.get_or_create(meeting=meeting, order=index, defaults={"title": question})

        votes = {item.order: item for item in meeting.items.all()}
        area = Decimal("60")
        for order, choice in ((1, Vote.Choice.FOR), (2, Vote.Choice.FOR), (3, Vote.Choice.ABSTAIN)):
            if order in votes:
                Vote.objects.get_or_create(
                    item=votes[order], person=owner,
                    defaults={"meeting": meeting, "choice": choice, "area": area, "method": "ЕСИА"},
                )
        MeetingAttendance.objects.get_or_create(meeting=meeting, person=owner, defaults={"confirmed": True})

        # собрание из ГИС
        gis_meeting, _ = Meeting.objects.get_or_create(
            external_id="GIS-OSS-2026-1",
            defaults=dict(
                house=house, title="Текущий ремонт (повестка из ГИС ЖКХ)",
                form=Meeting.Form.ABSENTEE, source=Meeting.Source.GIS,
                status=Meeting.Status.OPEN, initiator="Администрация",
                opens_at=timezone.now(), closes_at=timezone.now() + timedelta(days=14),
            ),
        )
        AgendaItem.objects.get_or_create(meeting=gis_meeting, order=1, defaults={"title": "Утвердить перечень работ"})

        # чат: опрос и коллективное обращение
        poll, _ = Post.objects.get_or_create(
            house=house, title="Нужен ли ремонт в подъезде?",
            defaults={"author": owner, "kind": Post.Kind.POLL, "text": "Обсудим объём работ."},
        )
        for index, option in enumerate(["Нужен косметический", "Нужен капитальный", "Пока не нужен"], start=1):
            PollOption.objects.get_or_create(post=poll, order=index, defaults={"text": option})
        PollVote.objects.get_or_create(
            post=poll, person=owner, defaults={"option": poll.options.first()}
        )
        appeal, _ = Post.objects.get_or_create(
            house=house, title="Протечка кровли над 3 подъездом",
            defaults={
                "author": owner, "kind": Post.Kind.APPEAL,
                "text": "Просим включить в план текущего ремонта.",
                "appeal_target": "Управляющая организация",
            },
        )
        AppealSign.objects.get_or_create(post=appeal, person=owner, defaults={"comment": "Поддерживаю"})

        # ключи
        storage, _ = StoragePlace.objects.get_or_create(
            house=house, name="Сейф в офисе ТСЖ",
            defaults={"location": "ул. Садовая, 52, кв. 1", "is_locked": True, "responsible": owner},
        )
        key, _ = Key.objects.get_or_create(
            house=house, code="К-03",
            defaults=dict(title="Подвал, техпомещение", kind=Key.Kind.BASEMENT,
                          copies=2, storage_place=storage, responsible=owner),
        )
        if key.status != Key.Status.ISSUED:
            key.status = Key.Status.ISSUED
            key.save(update_fields=["status"])
            KeyIssue.objects.get_or_create(
                key=key, person=owner, defaults={
                    "issued_to": "Иванов И. И. (подрядчик)", "organization": "ТеплоСервис",
                    "purpose": "Ремонт стояка", "issued_by": admin,
                    "planned_return_at": timezone.now() - timedelta(days=2),
                },
            )

        # ГИС очередь и аренда
        GisSettings.objects.filter(pk=1).update(is_enabled=True, mock_mode=True)
        GisMessage.objects.get_or_create(
            kind=GisMessage.Kind.READING, object_id=1,
            defaults={"payload": "<MeterReading/>", "status": GisMessage.Status.SENT, "sent_at": timezone.now()},
        )
        Tenancy.objects.get_or_create(
            premise=premise, tenant=owner,
            defaults={"owner": owner, "number": "А-1/2026", "can_submit_readings": True, "is_active": True},
        )

        admin_person = getattr(admin, "person", None) if admin else None
        if admin_person is None and admin is not None:
            admin_person = Person.objects.create(
                full_name="Администратор (демо)", phone="", user=admin
            )
        if admin_person is not None and premise is not None:
            admin_person.role = Person.Role.CHAIRMAN
            admin_person.save(update_fields=["role"])
            Ownership.objects.get_or_create(
                premise=premise, person=admin_person,
                defaults={"is_owner": True},
            )
            Ownership.objects.filter(premise=premise, person=admin_person).update(
                is_verified=True, verified_at=timezone.now(),
                verified_until=timezone.localdate() + timedelta(days=365),
            )

        recorded = record_new(before)
        self.stdout.write(self.style.SUCCESS(
            f"Демо готово (записано объектов: {recorded}): домов {House.objects.count()}, приборов {Meter.objects.count()}, "
            f"актов {Act.objects.count()}, ОСС {Meeting.objects.count()}, "
            f"сообщений чата {Post.objects.count()}, ключей {Key.objects.count()}."
        ))
