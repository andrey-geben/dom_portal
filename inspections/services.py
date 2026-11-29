"""Типовые чек-листы осмотров по конструктивным элементам."""
from datetime import date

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
    defect.save(update_fields=["status"])
    return defect


def next_action(defect: Defect) -> str | None:
    return {
        Defect.Status.FOUND: "claim",
        Defect.Status.CLAIMED: "fix",
        Defect.Status.FIXED: "verify",
    }.get(defect.status)
