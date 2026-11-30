from django.contrib import messages
from django.shortcuts import render

from core.models import House
from core.permissions import desk_required


@desk_required
def desk_gis(request):
    """Проверка подключения к ГИС ЖКХ с диагностикой."""
    from core.audit import log

    from .client import diagnose
    from .models import GisExchangeLog, GisSettings

    settings_obj = GisSettings.get()
    result = None

    if request.method == "POST":
        result = diagnose(settings_obj)
        log(request, "update", settings_obj, note="Проверка подключения ГИС ЖКХ")
        if result["ok"]:
            messages.success(request, result.get("message", "Подключение работает."))
        else:
            messages.error(request, result.get("message", "Проверка не пройдена."))

    return render(
        request,
        "giszhkh/desk_gis.html",
        {
            "settings": settings_obj,
            "result": result,
            "logs": GisExchangeLog.objects.all()[:10],
            "house": House.objects.first(),
        },
    )
