"""Очередь и формирование сообщений в ГИС ЖКХ (Приказ № 856/пр)."""
from __future__ import annotations

from xml.etree import ElementTree as ET

from django.utils import timezone

from .models import GisMessage

NS = "http://dom.gosuslugi.ru/schema/integration/base/"


def _root(tag: str) -> ET.Element:
    return ET.Element(tag, {"xmlns": NS})


def build_reading_payload(reading) -> str:
    root = _root("MeterReading")
    ET.SubElement(root, "HouseGUID").text = getattr(reading.meter.house, "gis_guid", "") or ""
    ET.SubElement(root, "PremiseNumber").text = (
        reading.meter.premise.number if reading.meter.premise_id else ""
    )
    ET.SubElement(root, "MeterSerial").text = reading.meter.serial
    ET.SubElement(root, "Period").text = reading.period.strftime("%Y-%m")
    ET.SubElement(root, "Tariff").text = reading.tariff or "single"
    ET.SubElement(root, "Value").text = str(reading.value)
    ET.SubElement(root, "Source").text = reading.source
    ET.SubElement(root, "SubmittedAt").text = timezone.now().isoformat()
    return ET.tostring(root, encoding="unicode")


def build_act_payload(act) -> str:
    root = _root("ActOfWork")
    ET.SubElement(root, "HouseGUID").text = getattr(act.house, "gis_guid", "") or ""
    ET.SubElement(root, "Number").text = act.number
    ET.SubElement(root, "Period").text = act.period.strftime("%Y-%m")
    ET.SubElement(root, "Contractor").text = act.contractor_name
    ET.SubElement(root, "Total").text = f"{act.total:.2f}"
    ET.SubElement(root, "Status").text = act.status
    ET.SubElement(root, "SignedAt").text = act.signed_at.isoformat() if act.signed_at else ""
    for item in act.items.all():
        node = ET.SubElement(root, "Work")
        ET.SubElement(node, "Title").text = item.title
        ET.SubElement(node, "Unit").text = item.unit
        ET.SubElement(node, "Quantity").text = f"{item.quantity:.3f}"
        ET.SubElement(node, "Price").text = f"{item.price:.2f}"
    return ET.tostring(root, encoding="unicode")


def build_ticket_payload(ticket) -> str:
    root = _root("Ticket")
    ET.SubElement(root, "Number").text = ticket.number or str(ticket.pk)
    ET.SubElement(root, "CreatedAt").text = ticket.created_at.isoformat()
    ET.SubElement(root, "Category").text = ticket.category
    ET.SubElement(root, "Title").text = ticket.title
    ET.SubElement(root, "Status").text = ticket.status
    ET.SubElement(root, "Deadline").text = ticket.due_at.isoformat() if ticket.due_at else ""
    return ET.tostring(root, encoding="unicode")


def enqueue(kind: str, object_id: int, payload: str) -> GisMessage:
    message, _ = GisMessage.objects.get_or_create(
        kind=kind,
        object_id=object_id,
        status=GisMessage.Status.PENDING,
        defaults={"payload": payload},
    )
    return message


def enqueue_reading(reading) -> GisMessage:
    return enqueue(GisMessage.Kind.READING, reading.pk, build_reading_payload(reading))


def enqueue_act(act) -> GisMessage:
    return enqueue(GisMessage.Kind.ACT, act.pk, build_act_payload(act))


def enqueue_ticket(ticket) -> GisMessage:
    return enqueue(GisMessage.Kind.TICKET, ticket.pk, build_ticket_payload(ticket))


def build_meeting_payload(meeting) -> str:
    root = _root("MeetingResults")
    ET.SubElement(root, "ExternalId").text = meeting.external_id or str(meeting.pk)
    ET.SubElement(root, "Title").text = meeting.title
    ET.SubElement(root, "ProtocolNumber").text = meeting.protocol_number
    ET.SubElement(root, "ProtocolDate").text = (
        meeting.protocol_date.isoformat() if meeting.protocol_date else ""
    )
    ET.SubElement(root, "Status").text = meeting.status
    for item in meeting.items.all():
        result = item.results()
        node = ET.SubElement(root, "Question")
        ET.SubElement(node, "Order").text = str(item.order)
        ET.SubElement(node, "Title").text = item.title
        ET.SubElement(node, "For").text = str(result["for"])
        ET.SubElement(node, "Against").text = str(result["against"])
        ET.SubElement(node, "Abstain").text = str(result["abstain"])
        ET.SubElement(node, "Decision").text = item.decision
    return ET.tostring(root, encoding="unicode")


def enqueue_meeting(meeting) -> GisMessage:
    return enqueue(GisMessage.Kind.MEETING, meeting.pk, build_meeting_payload(meeting))


def send_now(message) -> bool:
    """Отправить сообщение немедленно (или отметить отправленным в демо-режиме)."""
    from django.utils import timezone

    from .models import GisMessage, GisSettings

    settings_obj = GisSettings.get()
    if not settings_obj.is_enabled:
        return False

    message.attempts += 1

    if settings_obj.mock_mode:
        message.status = GisMessage.Status.SENT
        message.sent_at = timezone.now()
        message.last_error = ""
        message.save()
        return True

    record = None
    started = 0.0
    try:
        import requests

        from .integration_log import finish_exchange, log_exchange

        record, started = log_exchange(settings_obj.endpoint_url, message.payload, message=message)
        response = requests.post(
            settings_obj.endpoint_url,
            data=message.payload.encode("utf-8"),
            headers={"Content-Type": "application/xml", "SOAPAction": settings_obj.soap_action},
            timeout=getattr(settings_obj, "timeout_seconds", 30),
        )
        finish_exchange(record, started, status=response.status_code, body=response.text)
        if response.ok:
            message.status = GisMessage.Status.SENT
            message.sent_at = timezone.now()
            message.last_error = ""
            message.save()
            return True
        message.status = GisMessage.Status.ERROR
        message.last_error = f"HTTP {response.status_code}"[:300]
    except Exception as exc:  # noqa: BLE001
        if record is not None:
            try:
                finish_exchange(record, started, error=str(exc))
            except Exception:
                pass
        message.status = GisMessage.Status.ERROR
        message.last_error = str(exc)[:300]

    message.save()
    return False
