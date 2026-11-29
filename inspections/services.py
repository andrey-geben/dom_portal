"""Типовые чек-листы осмотров по конструктивным элементам."""
from datetime import date, timedelta

from django.core.mail import send_mail
from django.utils import timezone

from core.services import send_to_staff

from .models import Defect, Element, Inspection, InspectionItem

CHECKLIST: dict[str, list[str]] = {
    Element.ROOF: [
        "Состояние кровельного покрытия",
        "Водосточные воронки и желоба",
        "Парапеты и ограждения",
        "Выход на кровлю, дверь и замок",
    ],
    Element.FACADE: [
        "Отделка фасада, трещины и разрушения",
        "Балконы, козырьки, водоотливы",
        "Отмостка по периметру",
        "Наружные водостоки",
    ],
    Element.BASEMENT: [
        "Подтопление и сырость",
        "Трубопроводы и изоляция",
        "Запорная арматура и узлы учёта",
        "Освещение и доступ",
    ],
    Element.STAIRS: [
        "Ступени и лестничные площадки",
        "Перила и ограждения",
        "Окна и двери лестничной клетки",
        "Освещение",
    ],
    Element.WINDOWS: [
        "Окна и двери мест общего пользования",
        "Доводчики и замки",
        "Остекление и целостность",
    ],
    Element.ENGINEERING: [
        "Система отопления",
        "ХВС и ГВС",
        "Канализация",
        "Электроснабжение и ВРУ",
        "Вентиляция",
    ],
    Element.YARD: [
        "Покрытие и бордюры",
        "Освещение территории",
        "Малые формы и площадки",
        "Контейнерная площадка",
    ],
}


def build_checklist(inspection: Inspection) -> int:
    """Заполнить осмотр пунктами по всем элементам. Возвращает число пунктов."""
    if inspection.items.exists():
        return 0

    order = 0
    items = []
    for element, questions in CHECKLIST.items():
        for question in questions:
            items.append(
                InspectionItem(
                    inspection=inspection,
                    element=element,
                    question=question,
                    order=order,
                )
            )
            order += 1

    InspectionItem.objects.bulk_create(items)
    return len(items)


def checklist_for(element: str) -> list[str]:
    return CHECKLIST.get(element, [])


def claim_defect(defect: Defect, contractor: str, today: date | None = None) -> Defect:
    """Предъявить дефект управляющей компании."""
    if defect.status != Defect.Status.FOUND:
        raise ValueError("Предъявить можно только выявленный дефект.")

    defect.status = Defect.Status.CLAIMED
    defect.contractor = (contractor or "").strip()[:120]
    defect.claimed_at = today or date.today()
    defect.save(update_fields=["status", "contractor", "claimed_at"])
    return defect


def mark_defect_fixed(defect: Defect, today: date | None = None) -> Defect:
    """Зафиксировать устранение."""
    if defect.status != Defect.Status.CLAIMED:
        raise ValueError("Устранённым можно отметить только предъявленный дефект.")

    defect.status = Defect.Status.FIXED
    defect.fixed_at = today or date.today()
    defect.save(update_fields=["status", "fixed_at"])
    return defect


def verify_defect(defect: Defect) -> Defect:
    """Проверить устранение."""
    if defect.status != Defect.Status.FIXED:
        raise ValueError("Проверить можно только устранённый дефект.")

    defect.status = Defect.Status.VERIFIED
    defect.verified_at = date.today()
    defect.save(update_fields=["status", "verified_at"])
    return defect


def next_action(defect: Defect) -> str | None:
    return {
        Defect.Status.FOUND: "claim",
        Defect.Status.CLAIMED: "fix",
        Defect.Status.FIXED: "verify",
    }.get(defect.status)


# Годовой план: общие весенний и осенний плюс частичные по элементам.
ANNUAL_PLAN = [
    (Inspection.Kind.PARTIAL, 3, 15, "Кровля и водостоки"),
    (Inspection.Kind.SPRING, 4, 15, ""),
    (Inspection.Kind.PARTIAL, 5, 15, "Подвал и инженерные вводы"),
    (Inspection.Kind.PARTIAL, 7, 15, "Фасад и балконы"),
    (Inspection.Kind.AUTUMN, 9, 15, ""),
    (Inspection.Kind.PARTIAL, 11, 15, "Инженерные системы"),
]


def plan_year(house, year: int) -> list[Inspection]:
    """Создать план осмотров на год. Повторный вызов не дублирует."""
    created = []
    for kind, month, day, note in ANNUAL_PLAN:
        planned_date = date(year, month, day)
        inspection, was_created = Inspection.objects.get_or_create(
            house=house,
            kind=kind,
            planned_date=planned_date,
            defaults={"status": Inspection.Status.PLANNED, "notes": note},
        )
        if was_created:
            build_checklist(inspection)
            created.append(inspection)
    return created


def upcoming_inspections(days: int = 30, today: date | None = None):
    today = today or date.today()
    return Inspection.objects.filter(
        status=Inspection.Status.PLANNED,
        planned_date__lte=today + timedelta(days=days),
    ).order_by("planned_date")


def send_inspection_reminders(days: int = 30, today: date | None = None) -> dict:
    """Письма сотрудникам о ближайших осмотрах, не чаще раза в 7 дней."""
    today = today or date.today()
    sent = 0
    skipped = 0
    now = timezone.now()

    for inspection in upcoming_inspections(days, today):
        if inspection.reminded_at and (now - inspection.reminded_at).days < 7:
            skipped += 1
            continue

        label = inspection.get_kind_display()
        body = (
            f"Осмотр: {label}\n"
            f"Дата: {inspection.planned_date:%d.%m.%Y}\n"
            f"Пунктов в чек-листе: {inspection.items.count()}\n"
        )
        if inspection.is_overdue:
            body += "\nОсмотр просрочен — запланируйте дату.\n"
        body += "\nОткрыть: /desk/inspections/"

        send_to_staff(f"Осмотр {label} — {inspection.planned_date:%d.%m}", body)

        inspection.reminded_at = now
        inspection.save(update_fields=["reminded_at"])
        sent += 1

    return {"sent": sent, "skipped": skipped}
