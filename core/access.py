"""Правила доступа к помещениям и приборам учёта по ролям."""
from __future__ import annotations

from django.db.models import Q

from .models import Ownership, Premise, ReadingDelegation, Tenancy


def _person(user):
    person = getattr(user, "person", None)
    if person is None or not person.is_active:
        return None
    return person


def owned_premises(user) -> set[int]:
    person = _person(user)
    if person is None:
        return set()
    return set(
        Ownership.objects.filter(person=person).values_list("premise_id", flat=True)
    )


def tenancy_premises(user, readings_only: bool = False) -> set[int]:
    person = _person(user)
    if person is None:
        return set()
    query = Tenancy.objects.filter(tenant=person, is_active=True)
    if readings_only:
        query = query.filter(can_submit_readings=True)
    return set(query.values_list("premise_id", flat=True))


def delegated_premises(user) -> set[int]:
    person = _person(user)
    if person is None:
        return set()
    query = ReadingDelegation.objects.filter(delegate=person, is_active=True)
    from django.utils import timezone

    today = timezone.localdate()
    ids = []
    for delegation in query:
        if not delegation.is_valid_now:
            continue
        ids.append(delegation.premise_id)
    return set(ids)


def viewable_premises(user) -> set[int]:
    return owned_premises(user) | tenancy_premises(user) | delegated_premises(user)


def readable_premises(user) -> set[int]:
    """Помещения, по которым можно передавать показания."""
    return owned_premises(user) | tenancy_premises(user, readings_only=True) | delegated_premises(user)


def can_view_meter(user, meter) -> bool:
    if getattr(user, "is_staff", False):
        return True
    if not getattr(user, "is_authenticated", False) or meter.premise_id is None:
        return False
    return meter.premise_id in viewable_premises(user)


def can_submit_meter(user, meter) -> bool:
    if not getattr(user, "is_authenticated", False) or meter.premise_id is None:
        return False
    if user.is_staff:
        return True
    return meter.premise_id in readable_premises(user)


def role_of(user, premise_id: int) -> str:
    """Собственник / арендатор / по делегированию — для подписи в интерфейсе."""
    if premise_id in owned_premises(user):
        return "owner"
    if premise_id in tenancy_premises(user):
        return "tenant"
    if premise_id in delegated_premises(user):
        return "delegate"
    return ""
