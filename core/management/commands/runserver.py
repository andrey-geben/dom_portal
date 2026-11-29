"""runserver по умолчанию на 127.0.0.1:7900 (порт 8000 занят BuildDoc)."""
from django.contrib.staticfiles.management.commands.runserver import (
    Command as StaticfilesRunserverCommand,
)


class Command(StaticfilesRunserverCommand):
    default_port = "7900"
