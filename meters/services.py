"""Логика напоминаний о поверке приборов учёта."""
from datetime import date

from django.conf import settings
from django.core.mail import send_mail

from .models import Meter, VerificationNotice

DUE_30_DAYS = 30
DUE_60_DAYS = 60

KIND_LABELS = {
    VerificationNotice.Kind.EXPIRED: "просрочена",
    VerificationNotice.Kind.DUE_30: "истекает в течение 30 дней",
    VerificationNotice.Kind.DUE_60: "истекает в течение 60 дней",
}


def classify(meter: Meter, today: date | None = None) -> str | None:
    """Вернуть вид напоминания для прибора или None, если поверка ещё далеко."""
    today = today or date.today()
    next_date = meter.next_verification
    if not next_date:
        return None

    days = (next_date - today).days
    if days < 0:
        return VerificationNotice.Kind.EXPIRED
    if days <= DUE_30_DAYS:
        return VerificationNotice.Kind.DUE_30
    if days <= DUE_60_DAYS:
        return VerificationNotice.Kind.DUE_60
    return None


def due_meters(today: date | None = None) -> list[tuple[Meter, str]]:
    """Приборы, по которым пора напомнить о поверке, — сначала самые срочные."""
    today = today or date.today()
    meters = (
        Meter.objects.filter(status=Meter.Status.ACTIVE, verified_on__isnull=False)
        .select_related("premise")
        .order_by("premise__number")
    )

    result = []
    for meter in meters:
        kind = classify(meter, today)
        if kind:
            result.append((meter, kind))

    result.sort(key=lambda item: item[0].next_verification)
    return result


def meter_owner(meter: Meter):
    """Текущий собственник помещения по прибору."""
    ownership = (
        meter.premise.ownerships.filter(is_owner=True, date_to__isnull=True)
        .select_related("person")
        .first()
    )
    return ownership.person if ownership else None


def send_reminders(today: date | None = None, dry_run: bool = False) -> dict:
    """Создать и отправить напоминания. Повторный запуск не дублирует письма."""
    today = today or date.today()
    sent = 0
    skipped = 0
    details = []

    for meter, kind in due_meters(today):
        next_date = meter.next_verification
        owner = meter_owner(meter)

        if dry_run:
            exists = VerificationNotice.objects.filter(
                meter=meter, kind=kind, verification_date=next_date
            ).exists()
            if exists:
                skipped += 1
                continue
        else:
            _, created = VerificationNotice.objects.get_or_create(
                meter=meter,
                kind=kind,
                verification_date=next_date,
                defaults={"channel": "email" if owner and owner.email else "console", "recipient": owner},
            )
            if not created:
                skipped += 1
                continue

        if not dry_run:
            subject = f"Поверка прибора {meter.serial} — {KIND_LABELS[kind]}"
            body = (
                f"Прибор: {meter.get_kind_display()} {meter.serial}.\n"
                f"Помещение: №{meter.premise.number}.\n"
                f"Срок поверки: {next_date:%d.%m.%Y}.\n\n"
                "Поверку можно пройти в любой аккредитованной лаборатории. "
                "После поверки передайте свидетельство в правление ТСЖ."
            )
            if owner and owner.email:
                send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [owner.email], fail_silently=True)

        sent += 1
        details.append(
            {
                "meter": meter,
                "kind": kind,
                "label": KIND_LABELS[kind],
                "owner": owner,
                "days": (next_date - today).days,
            }
        )

    return {"sent": sent, "skipped": skipped, "details": details, "today": today}
