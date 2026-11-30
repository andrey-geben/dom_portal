"""Реестр демонстрационных данных и их удаление."""
from __future__ import annotations

from django.apps import apps

from .models import DemoRecord

# Порядок удаления: сначала зависимые, затем родительские.
DELETE_ORDER = [
    "chat.AppealSign", "chat.PollVote", "chat.PollOption", "chat.Post",
    "voting.MeetingAttendance", "voting.Vote", "voting.AgendaItem", "voting.Meeting",
    "keys.KeyIssue", "keys.Key", "keys.StoragePlace",
    "acts.ActSignature", "acts.ActItem", "acts.Act", "acts.Agreement",
    "inspections.Defect", "inspections.InspectionItem", "inspections.Inspection",
    "tickets.TicketPhoto", "tickets.Ticket",
    "meters.Reading", "meters.Meter",
    "core.OwnershipProof", "core.ConsentRecord", "core.Tenancy",
    "core.ReadingDelegation", "core.Ownership", "core.Person",
    "core.Premise", "core.House",
    "giszhkh.GisMessage",
]


def snapshot() -> dict[str, int]:
    """Максимальные идентификаторы до создания демо-данных."""
    result: dict[str, int] = {}
    for label in DELETE_ORDER:
        model = apps.get_model(label)
        last = model.objects.order_by("-pk").values_list("pk", flat=True).first()
        result[label] = last or 0
    return result


def record_new(before: dict[str, int]) -> int:
    """Записать в реестр объекты, появившиеся после снимка."""
    created = 0
    for label, last_pk in before.items():
        model = apps.get_model(label)
        ids = model.objects.filter(pk__gt=last_pk).values_list("pk", flat=True)
        for object_id in ids:
            _, is_new = DemoRecord.objects.get_or_create(
                model_label=label, object_id=object_id
            )
            created += int(is_new)
    return created


def registry_count() -> int:
    return DemoRecord.objects.count()


def purge() -> dict[str, int]:
    """Удалить все объекты из реестра демо-данных."""
    deleted: dict[str, int] = {}
    records = list(DemoRecord.objects.all())

    for label in DELETE_ORDER:
        ids = [record.object_id for record in records if record.model_label == label]
        if not ids:
            continue
        model = apps.get_model(label)
        count, _ = model.objects.filter(pk__in=ids).delete()
        if count:
            deleted[label] = count

    DemoRecord.objects.all().delete()
    return deleted
