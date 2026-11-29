"""Демо-данные: дом Садовая 52, 97 квартир, приборы и показания."""
import io
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from core.models import House, Ownership, Person, Premise, RegistrationRequest
from inspections.models import Defect, Element, Inspection, InspectionItem
from inspections.services import build_checklist, plan_year
from meters.models import Meter, Reading, add_months
from tickets.models import SLA, Ticket, TicketPhoto
from video.models import Camera

class Command(BaseCommand):
    help = "Создаёт демонстрационные данные дома (идемпотентно)"

    @staticmethod
    def _demo_image(text: str, color: tuple[int, int, int]) -> ContentFile:
        image = Image.new("RGB", (900, 600), color)
        draw = ImageDraw.Draw(image)
        try:
            font = ImageFont.truetype("arialbd.ttf", 52)
        except OSError:
            font = ImageFont.load_default()
        box = draw.textbbox((0, 0), text, font=font)
        draw.text(((900 - box[2]) / 2, (600 - box[3]) / 2), text, font=font, fill="white")
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=85)
        return ContentFile(buffer.getvalue(), name="demo.jpg")

    def handle(self, *args, **options):
        house, _ = House.objects.update_or_create(
            address="ул. Садовая, 52",
            defaults=dict(
                name="ТСЖ «На садовой»",
                city="Нижний Тагил",
                cadastral_number="66:56:0601008:500",
                year_built=2003,
                floors=14,
                entrances=1,
                total_area="6216.13",
                living_area="6267.98",
                wall_material="блочные",
                roof_type="плоская",
                management="ТСЖ «На садовой»",
                management_phone="+7 (3435) 41-20-52",
                management_email="info@sadovaya52.ru",
                management_hours="Пн–Пт 09:00–18:00, обед 13:00–14:00",
                emergency_phone="+7 (3435) 41-20-99",
                latitude="57.900093",
                longitude="59.996349",
                data_source=House.Source.OSM,
            ),
        )
        self.stdout.write(f"Дом: {house}")

        created = 0
        for number in range(1, 98):
            floor = (number - 1) // 7 + 1
            area = 32 + (number % 7) * 7
            rooms = 1 + number % 3
            _, was_created = Premise.objects.update_or_create(
                house=house,
                number=str(number),
                defaults=dict(kind=Premise.Kind.APARTMENT, floor=floor, area=area, rooms=rooms),
            )
            created += int(was_created)
        self.stdout.write(f"Помещений создано: {created}, всего: {house.premises.count()}")

        for i in range(1, 9):
            person, _ = Person.objects.update_or_create(
                full_name=f"Собственник {i}",
                defaults=dict(phone=f"+7 900 000-00-{i:02d}", email=f"owner{i}@example.ru"),
            )
            user_model = get_user_model()
            user, _ = user_model.objects.get_or_create(username=person.phone_normalized)
            user.set_unusable_password()
            user.save()
            if person.user_id != user.id:
                person.user = user
                person.save()
            premise = Premise.objects.get(house=house, number=str(i))
            Ownership.objects.get_or_create(premise=premise, person=person, defaults=dict(is_owner=True))
        self.stdout.write("Собственники: 8 (с доступом по телефону)")

        meters_created = 0
        verify_dates = [
            date(2020, 6, 1),    # поверка просрочена
            date(2020, 12, 20),  # истекает в течение 30 дней
            date(2021, 1, 20),   # истекает в течение 60 дней
            date(2024, 5, 1),    # в порядке
        ]
        for number in range(1, 11):
            premise = Premise.objects.get(house=house, number=str(number))
            for kind, prefix in ((Meter.Kind.COLD_WATER, "HVS"), (Meter.Kind.HOT_WATER, "GVS")):
                _, was_created = Meter.objects.update_or_create(
                    serial=f"{prefix}-{number:04d}",
                    defaults=dict(
                        premise=premise,
                        kind=kind,
                        model_name="Демо-счётчик",
                        installed_on=date(2019, 5, 1),
                        verified_on=verify_dates[(number - 1) % 4],
                        mpi_months=72,
                        location="санузел",
                    ),
                )
                meters_created += int(was_created)
        self.stdout.write(f"Приборов создано: {meters_created}, всего: {Meter.objects.count()}")

        period = date.today().replace(day=1)
        readings = 0
        for index, meter in enumerate(Meter.objects.order_by("id")[:6], start=1):
            value = 100 + index * 10
            for back in range(5, -1, -1):
                month = add_months(period, -back)
                step = 2 + (index % 3)
                if index == 1 and back == 2:
                    step = 45  # демонстрационная аномалия
                value += step
                _, was_created = Reading.objects.update_or_create(
                    meter=meter,
                    period=month,
                    defaults=dict(
                        value=value,
                        source=Reading.Source.ADMIN,
                        status=Reading.Status.CONFIRMED,
                    ),
                )
                readings += int(was_created)
        self.stdout.write(f"Показаний создано: {readings}")

        demo_requests = [
            ("Новиков Николай Николаевич", "+7 900 000-00-42", "novikov@example.ru", "42", "Собственник с 2024 года"),
            ("Кузнецова Анна Сергеевна", "+7 900 000-00-73", "kuznecova@example.ru", "73", ""),
        ]
        requests_created = 0
        for full_name, phone, email, number, comment in demo_requests:
            _, was_created = RegistrationRequest.objects.get_or_create(
                phone_normalized="+7" + "".join(ch for ch in phone if ch.isdigit())[-10:],
                status=RegistrationRequest.Status.PENDING,
                defaults=dict(
                    full_name=full_name,
                    phone=phone,
                    email=email,
                    premise_number=number,
                    comment=comment,
                ),
            )
            requests_created += int(was_created)
        self.stdout.write(f"Заявок на регистрацию: {requests_created}")

        demo_tickets = [
            dict(
                title="Протечка под мойкой",
                premise="1",
                category=Ticket.Category.PLUMBING,
                priority=Ticket.Priority.URGENT,
                status=Ticket.Status.NEW,
                description="Вода на полу под раковиной, капает с сифона.",
            ),
            dict(
                title="Не работает лампа в подъезде",
                premise=None,
                category=Ticket.Category.ELECTRIC,
                priority=Ticket.Priority.NORMAL,
                status=Ticket.Status.IN_PROGRESS,
                assigned_to="Слесарь УК",
                description="Вторая лампа на площадке 7 этажа.",
            ),
            dict(
                title="Шум в стояке ГВС",
                premise="12",
                category=Ticket.Category.HEATING,
                priority=Ticket.Priority.HIGH,
                status=Ticket.Status.ACCEPTED,
                description="Гул в стояке после включения горячей воды.",
            ),
            dict(
                title="Засор водосточной воронки",
                premise=None,
                category=Ticket.Category.ROOF,
                priority=Ticket.Priority.NORMAL,
                status=Ticket.Status.DONE,
                resolution="Воронка прочищена, вода уходит.",
            ),
            dict(
                title="Дует из входной двери",
                premise="1",
                category=Ticket.Category.ENTRANCE,
                priority=Ticket.Priority.LOW,
                status=Ticket.Status.DONE,
                resolution="Заменён уплотнитель, доводчик отрегулирован.",
            ),
        ]
        tickets_created = 0
        for data in demo_tickets:
            number = data.pop("premise", None)
            premise = Premise.objects.get(house=house, number=number) if number else None
            ticket, was_created = Ticket.objects.get_or_create(
                house=house,
                title=data["title"],
                premise=premise,
                defaults=data,
            )
            if was_created and ticket.status == Ticket.Status.DONE:
                ticket.closed_at = timezone.now()
                ticket.save(update_fields=["closed_at"])
            if ticket.due_at is None and ticket.status not in (Ticket.Status.DONE, Ticket.Status.REJECTED):
                ticket.due_at = timezone.now() + SLA.get(ticket.priority, SLA["normal"])
                ticket.save(update_fields=["due_at"])
            if premise and ticket.author_id is None:
                ownership = (
                    premise.ownerships.filter(is_owner=True, date_to__isnull=True)
                    .select_related("person")
                    .first()
                )
                if ownership:
                    ticket.author = ownership.person
                    ticket.save(update_fields=["author"])
            tickets_created += int(was_created)
        self.stdout.write(f"Заявок создано: {tickets_created}")

        backdate = {
            "Дует из входной двери": (timedelta(days=4), timedelta(days=3, hours=2)),
            "Засор водосточной воронки": (timedelta(days=6), timedelta(days=5, hours=6)),
            "Протечка под мойкой": (timedelta(days=1), None),
        }
        for title, (created_delta, closed_delta) in backdate.items():
            ticket = Ticket.objects.filter(house=house, title=title).first()
            if ticket is None:
                continue
            updates = {"created_at": timezone.now() - created_delta}
            if closed_delta is not None:
                updates["closed_at"] = timezone.now() - closed_delta
            Ticket.objects.filter(pk=ticket.pk).update(**updates)

        photos_created = 0
        for ticket in Ticket.objects.filter(house=house):
            if ticket.photos.exists():
                continue
            if ticket.status == Ticket.Status.DONE and "Дует" in ticket.title:
                TicketPhoto.objects.create(
                    ticket=ticket,
                    image=self._demo_image("До: дует из двери", (120, 60, 60)),
                    kind=TicketPhoto.Kind.BEFORE,
                    caption="До ремонта",
                )
                TicketPhoto.objects.create(
                    ticket=ticket,
                    image=self._demo_image("После: уплотнитель заменён", (30, 130, 90)),
                    kind=TicketPhoto.Kind.AFTER,
                    caption="После ремонта",
                )
                photos_created += 2
            elif "Протечка" in ticket.title:
                TicketPhoto.objects.create(
                    ticket=ticket,
                    image=self._demo_image("До: вода под раковиной", (120, 60, 60)),
                    kind=TicketPhoto.Kind.BEFORE,
                    caption="При осмотре",
                )
                photos_created += 1
        self.stdout.write(f"Фотографий создано: {photos_created}")

        autumn, autumn_created = Inspection.objects.get_or_create(
            house=house,
            kind=Inspection.Kind.AUTUMN,
            planned_date=date(2026, 9, 15),
            defaults=dict(
                status=Inspection.Status.DONE,
                fact_date=date(2026, 9, 17),
                inspector="Петров С. В.",
                notes="Замечания по кровле переданы в УК, срок устранения — 30 дней.",
            ),
        )
        if autumn_created:
            build_checklist(autumn)
            autumn.items.filter(question__contains="ворон").update(
                result=InspectionItem.Result.DEFECT,
                comment="Засор, вода стоит на кровле",
            )
            autumn.items.exclude(question__contains="ворон").update(result=InspectionItem.Result.OK)

        spring, spring_created = Inspection.objects.get_or_create(
            house=house,
            kind=Inspection.Kind.SPRING,
            planned_date=date(2027, 4, 15),
            defaults=dict(status=Inspection.Status.PLANNED, inspector=""),
        )
        if spring_created:
            build_checklist(spring)

        plan_year(house, date.today().year + 1)

        demo_defects = [
            dict(
                element=Element.ROOF,
                title="Засор водосточной воронки №2",
                description="Вода стоит на кровле, воронка забита листвой.",
                severity=Defect.Severity.HIGH,
                status=Defect.Status.CLAIMED,
                contractor="УК «Квартал-НТ»",
                inspection=autumn,
                found_at=date(2026, 9, 17),
                claimed_at=date(2026, 9, 19),
            ),
            dict(
                element=Element.FACADE,
                title="Трещина в отмостке у входа",
                description="Трещина длиной около 2 метров, просадка грунта.",
                severity=Defect.Severity.MEDIUM,
                status=Defect.Status.FOUND,
                found_at=date(2026, 11, 20),
            ),
            dict(
                element=Element.BASEMENT,
                title="Подтопление подвала весной",
                description="После таяния снега вода у входа в подвал.",
                severity=Defect.Severity.CRITICAL,
                status=Defect.Status.FIXED,
                contractor="УК «Квартал-НТ»",
                found_at=date(2026, 4, 10),
                fixed_at=date(2026, 5, 5),
            ),
        ]
        defects_created = 0
        for data in demo_defects:
            _, was_created = Defect.objects.get_or_create(
                house=house,
                title=data["title"],
                defaults={"premise": None, **data},
            )
            defects_created += int(was_created)
        self.stdout.write(f"Осмотров: {Inspection.objects.count()}, пунктов: {InspectionItem.objects.count()}")
        self.stdout.write(f"Дефектов создано: {defects_created}")

        demo_cameras = [
            ("Двор, обзор", Camera.Place.YARD, None, "yard-1"),
            ("Вход в подъезд", Camera.Place.ENTRANCE, 1, "entrance-1"),
            ("Лифтовой холл, 1 этаж", Camera.Place.LIFT_HALL, 1, "hall-1"),
            ("Лифтовой холл, 7 этаж", Camera.Place.LIFT_HALL, 7, "hall-7"),
            ("Кабина лифта 1", Camera.Place.LIFT, None, "lift-1"),
            ("Выход на крышу", Camera.Place.ROOF, 14, "roof-1"),
            ("Вход в подвал", Camera.Place.BASEMENT, None, "basement-1"),
            ("Парковка", Camera.Place.PARKING, None, "parking-1"),
        ]
        cameras_created = 0
        for order, (name, place, floor, path) in enumerate(demo_cameras):
            _, was_created = Camera.objects.get_or_create(
                stream_path=path,
                defaults=dict(name=name, place=place, floor=floor, sort_order=order),
            )
            cameras_created += int(was_created)
        self.stdout.write(f"Камер в реестре: {Camera.objects.count()} (создано {cameras_created})")

        pending_premise = Premise.objects.filter(house=house, number="42").first()
        if pending_premise:
            pending_owner = Ownership.objects.filter(premise=pending_premise).first()
            Meter.objects.get_or_create(
                serial="HVM-2024-042",
                defaults=dict(
                    premise=pending_premise,
                    kind=Meter.Kind.COLD_WATER,
                    model_name="СГВ-15",
                    installed_on=date(2024, 5, 1),
                    verified_on=date(2024, 5, 1),
                    mpi_months=72,
                    location="Кухня",
                    review_status=Meter.Review.PENDING,
                    submitted_by=pending_owner.person if pending_owner else None,
                    submitted_at=timezone.now(),
                ),
            )
            self.stdout.write("Приборов на проверке: " + str(Meter.objects.filter(review_status=Meter.Review.PENDING).count()))

        common_meters = [
            ("ODPU-HVS-1", Meter.Kind.COLD_WATER, "Ввод ХВС, подвал"),
            ("ODPU-GVS-1", Meter.Kind.HOT_WATER, "Ввод ГВС, подвал"),
            ("ODPU-EL-1", Meter.Kind.ELECTRICITY, "ВРУ, электрощитовая"),
        ]
        created_common = 0
        for serial, kind, location in common_meters:
            _, was_created = Meter.objects.get_or_create(
                serial=serial,
                defaults=dict(
                    house=house,
                    kind=kind,
                    model_name="ОДПУ",
                    mpi_months=48,
                    location=location,
                    status=Meter.Status.ACTIVE,
                ),
            )
            created_common += int(was_created)
        self.stdout.write(f"ОДПУ создано: {created_common}")

        chairman = (
            Person.objects.filter(ownerships__premise__house=house).order_by("id").first()
        )
        if chairman and chairman.role == Person.Role.RESIDENT:
            chairman.role = Person.Role.CHAIRMAN
            chairman.save(update_fields=["role"])
            self.stdout.write(f"Председатель правления: {chairman.full_name}")

        self.stdout.write(self.style.SUCCESS("Готово."))
