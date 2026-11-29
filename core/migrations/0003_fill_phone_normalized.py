import re

from django.db import migrations


def normalize(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 11 and digits[0] in "78":
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    return f"+{digits}" if digits else ""


def forwards(apps, schema_editor):
    Person = apps.get_model("core", "Person")
    for person in Person.objects.all().only("id", "phone"):
        normalized = normalize(person.phone)
        if normalized:
            Person.objects.filter(pk=person.pk).update(phone_normalized=normalized)


class Migration(migrations.Migration):
    dependencies = [("core", "0002_person_phone_normalized_person_user")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
